// SPDX-FileCopyrightText: Copyright 2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstring>
#include <limits>
#include <memory>
#include <mutex>
#include <string>
#include <string_view>
#include <thread>
#include <vector>

#include "common/logging/log.h"
#include "core/libraries/network/net.h"
#include "core/libraries/network/sockets.h"
#include "core/libraries/np/np_error.h"
#include "core/libraries/np/np_matching2/np_matching2_internal.h"
#include "core/libraries/np/np_matching2/np_matching2_mm.h"
#include "core/libraries/np/np_matching2/np_matching2_signaling.h"
#include "core/libraries/np/np_signaling/np_signaling_stubs.h"

namespace Libraries::Np::NpMatching2 {

namespace {

constexpr s32 kMatching2ConnInactive = 0;
constexpr s32 kMatching2ConnPending = 1;
constexpr s32 kMatching2ConnActive = 2;
constexpr auto kMatching2HandshakeRetry = std::chrono::milliseconds(350);
constexpr auto kMatching2HandshakeTimeout = std::chrono::seconds(10);
constexpr auto kMatching2StunPingInterval = std::chrono::seconds(5);

std::atomic<bool> g_matching2_stop{false};
std::mutex g_matching2_thread_mutex;
std::thread g_matching2_thread;

enum class Matching2HandshakeKind : u8 {
    Offer = 1,
    Accept = 2,
    Check = 3,
    CheckAck = 4,
};

#pragma pack(push, 1)
struct Matching2HandshakePacket {
    u8 magic[4] = {'S', 'H', 'A', 'D'};
    u8 type = 0x21;
    u8 kind = 0;
    u64 room_id = 0;
    u16 from_member_id = 0;
    u16 to_member_id = 0;
    u8 online_id_from[16]{};
    u32 mapped_addr = 0;
    u16 mapped_port = 0;
    u16 reserved = 0;
    u64 nonce = 0;
};
#pragma pack(pop)
static_assert(sizeof(Matching2HandshakePacket) == 0x32);

#pragma pack(push, 1)
struct Matching2StunPing {
    u8 cmd = 0x01;
    u8 online_id[ORBIS_NP_ONLINEID_MAX_LENGTH]{};
    u32 local_ip = 0;
};
#pragma pack(pop)
static_assert(sizeof(Matching2StunPing) == 21);

bool HasMatching2Magic(const Matching2HandshakePacket& pkt) {
    return pkt.magic[0] == 'S' && pkt.magic[1] == 'H' && pkt.magic[2] == 'A' &&
           pkt.magic[3] == 'D' && pkt.type == 0x21;
}

std::string OnlineIdToString(const Libraries::Np::OrbisNpOnlineId& online_id) {
    char buf[ORBIS_NP_ONLINEID_MAX_LENGTH + 1]{};
    std::memcpy(buf, online_id.data, ORBIS_NP_ONLINEID_MAX_LENGTH);
    return std::string(buf);
}

bool ShouldConnectToPeer(const RoomCache& room, OrbisNpMatching2RoomMemberId self,
                         OrbisNpMatching2RoomMemberId peer) {
    if (peer == 0 || peer == self) {
        return false;
    }
    if (room.signaling_type == ORBIS_NP_MATCHING2_SIGNALING_TYPE_NONE) {
        return false;
    }
    if (room.signaling_type == ORBIS_NP_MATCHING2_SIGNALING_TYPE_STAR &&
        room.signaling_main_member != 0) {
        return self == room.signaling_main_member || peer == room.signaling_main_member;
    }
    return true;
}

u32 GetRoomPingUsLocked(const ContextObject& ctx, OrbisNpMatching2RoomId roomId) {
    const auto room_it = ctx.room_cache.find(roomId);
    if (room_it == ctx.room_cache.end()) {
        return 0;
    }

    u64 total_ping = 0;
    u32 ping_count = 0;
    for (const auto& [member_id, member] : room_it->second.members) {
        if (member_id == ctx.my_member_id) {
            continue;
        }
        const auto peer_it = ctx.peers.find(member_id);
        if (peer_it == ctx.peers.end() || peer_it->second.ping_us == 0) {
            continue;
        }
        total_ping += peer_it->second.ping_us;
        ++ping_count;
    }

    return ping_count == 0 ? 0 : static_cast<u32>(total_ping / ping_count);
}

void MarkMatching2PeerActive(ContextObject& ctx, OrbisNpMatching2RoomId room_id,
                             OrbisNpMatching2RoomMemberId member_id, u32 addr, u16 port) {
    bool queue_established = false;
    OrbisNpMatching2ContextId ctx_id = 0;
    u32 logged_addr = 0;
    u16 logged_port = 0;
    {
        std::lock_guard lock(ctx.mutex);
        if (member_id == 0 || member_id == ctx.my_member_id) {
            return;
        }

        PeerInfo& peer = ctx.peers[member_id];
        peer.member_id = member_id;
        if (addr != 0) {
            peer.addr = addr;
        }
        if (port != 0) {
            peer.port = port;
        }
        const bool first_active = peer.status != kMatching2ConnActive;
        peer.status = kMatching2ConnActive;
        peer.handshake_started = true;

        if (first_active && !peer.sent_established) {
            peer.sent_established = true;
            queue_established = true;
            ctx_id = ctx.ctx_id;
            logged_addr = peer.addr;
            logged_port = peer.port;
        }
    }

    if (queue_established) {
        QueueMatching2SignalingEvent(ctx, room_id, member_id,
                                     ORBIS_NP_MATCHING2_SIGNALING_EVENT_ESTABLISHED, ORBIS_OK);
        LOG_INFO(Lib_NpMatching2,
                 "Matching2 signaling established: ctx={} room={} member={} addr={:#x}:{}", ctx_id,
                 room_id, member_id, logged_addr, Libraries::Net::sceNetNtohs(logged_port));
    }
}

bool SendMatching2Handshake(ContextObject& ctx, OrbisNpMatching2RoomId room_id,
                            OrbisNpMatching2RoomMemberId member_id, Matching2HandshakeKind kind,
                            u64 nonce) {
    u32 dst_addr = 0;
    u16 dst_port = 0;
    OrbisNpMatching2ContextId ctx_id = 0;
    OrbisNpMatching2RoomMemberId my_member_id = 0;
    Libraries::Np::OrbisNpOnlineId my_online_id{};
    std::string resolve_online_id;

    {
        std::lock_guard lock(ctx.mutex);
        auto room_it = ctx.room_cache.find(room_id);
        if (room_it == ctx.room_cache.end()) {
            return false;
        }
        auto member_it = room_it->second.members.find(member_id);
        if (member_it == room_it->second.members.end()) {
            return false;
        }

        PeerInfo& peer = ctx.peers[member_id];
        peer.member_id = member_id;
        if (peer.addr == 0 || peer.port == 0) {
            if (member_it->second.addr != 0 && member_it->second.port != 0) {
                peer.addr = member_it->second.addr;
                peer.port = member_it->second.port;
            } else {
                resolve_online_id = OnlineIdToString(member_it->second.np_id.handle);
            }
        }
        if (peer.online_id.data[0] == 0) {
            peer.online_id = member_it->second.np_id.handle;
        }
        dst_addr = peer.addr;
        dst_port = peer.port;
        ctx_id = ctx.ctx_id;
        my_member_id = ctx.my_member_id;
        my_online_id = ctx.online_id;
    }

    if ((dst_addr == 0 || dst_port == 0) && !resolve_online_id.empty()) {
        u32 resolved_addr = 0;
        u16 resolved_port = 0;
        if (RequestSignalingInfos(resolve_online_id, &resolved_addr, &resolved_port)) {
            dst_addr = resolved_addr;
            dst_port = resolved_port;
            std::lock_guard lock(ctx.mutex);
            auto peer_it = ctx.peers.find(member_id);
            if (peer_it != ctx.peers.end()) {
                peer_it->second.addr = resolved_addr;
                peer_it->second.port = resolved_port;
            }
        }
    }

    if (dst_addr == 0 || dst_port == 0) {
        LOG_WARNING(Lib_NpMatching2, "Matching2 signaling: unresolved endpoint room={} member={}",
                    room_id, member_id);
        return false;
    }

    Matching2HandshakePacket pkt{};
    pkt.kind = static_cast<u8>(kind);
    pkt.room_id = room_id;
    pkt.from_member_id = my_member_id;
    pkt.to_member_id = member_id;
    std::memcpy(pkt.online_id_from, my_online_id.data, ORBIS_NP_ONLINEID_MAX_LENGTH);
    pkt.mapped_addr = Net::GetP2PAdvertisedAddr();
    pkt.mapped_port = Net::GetP2PConfiguredPort() != 0
                          ? Libraries::Net::sceNetHtons(Net::GetP2PConfiguredPort())
                          : 0;
    pkt.nonce = nonce;

    const int rc = Net::P2PMatching2SendTo(&pkt, sizeof(pkt), dst_addr, dst_port);
    const auto now = std::chrono::steady_clock::now();
    {
        std::lock_guard lock(ctx.mutex);
        auto peer_it = ctx.peers.find(member_id);
        if (peer_it != ctx.peers.end()) {
            peer_it->second.last_send = now;
            if (kind == Matching2HandshakeKind::Check) {
                peer_it->second.last_check_send = now;
            }
        }
    }
    LOG_DEBUG(Lib_NpMatching2,
              "Matching2 handshake send kind={} ctx={} room={} {}->{} dst={:#x}:{} rc={}",
              static_cast<u8>(kind), ctx_id, room_id, my_member_id, member_id, dst_addr,
              Libraries::Net::sceNetNtohs(dst_port), rc);
    return rc >= 0;
}

std::shared_ptr<ContextObject> FindContextForMatching2Packet(const Matching2HandshakePacket& pkt) {
    const auto room_id = static_cast<OrbisNpMatching2RoomId>(pkt.room_id);
    for (u32 id = 1; id <= ContextManager::kMaxContexts; ++id) {
        auto ctx = ContextManager::Instance().Get(static_cast<OrbisNpMatching2ContextId>(id));
        if (!ctx) {
            continue;
        }
        std::lock_guard lock(ctx->mutex);
        if (ctx->room_id != pkt.room_id || ctx->my_member_id != pkt.to_member_id) {
            continue;
        }
        if (ctx->room_cache.find(room_id) != ctx->room_cache.end()) {
            return ctx;
        }
    }
    return nullptr;
}

void HandleMatching2HandshakePacket(u32 from_addr, u16 from_port,
                                    const Matching2HandshakePacket& pkt) {
    if (!HasMatching2Magic(pkt)) {
        return;
    }

    auto ctx = FindContextForMatching2Packet(pkt);
    if (!ctx) {
        LOG_DEBUG(Lib_NpMatching2, "Matching2 handshake: no ctx for room={} to_member={}",
                  pkt.room_id, pkt.to_member_id);
        return;
    }

    const auto room_id = static_cast<OrbisNpMatching2RoomId>(pkt.room_id);
    const auto member_id = static_cast<OrbisNpMatching2RoomMemberId>(pkt.from_member_id);
    const auto kind = static_cast<Matching2HandshakeKind>(pkt.kind);

    bool send_reply = false;
    Matching2HandshakeKind reply_kind = Matching2HandshakeKind::Offer;
    u64 reply_nonce = 0;
    bool mark_active = false;
    u32 active_addr = 0;
    u16 active_port = 0;

    {
        std::lock_guard lock(ctx->mutex);
        auto room_it = ctx->room_cache.find(room_id);
        if (room_it == ctx->room_cache.end() ||
            !ShouldConnectToPeer(room_it->second, ctx->my_member_id, member_id)) {
            return;
        }

        PeerInfo& peer = ctx->peers[member_id];
        peer.member_id = member_id;
        // The UDP source endpoint is what this peer's NAT actually exposed to us.
        // Prefer it over the self-reported mapping, because a NAT can translate
        // the sender's local UDP port.
        peer.addr = from_addr != 0 ? from_addr : pkt.mapped_addr;
        peer.port = from_port != 0 ? from_port : pkt.mapped_port;
        peer.status =
            peer.status == kMatching2ConnActive ? kMatching2ConnActive : kMatching2ConnPending;
        peer.handshake_started = true;
        SetNpOnlineId(peer.online_id,
                      std::string_view(reinterpret_cast<const char*>(pkt.online_id_from),
                                       ORBIS_NP_ONLINEID_MAX_LENGTH));
        active_addr = peer.addr;
        active_port = peer.port;

        switch (kind) {
        case Matching2HandshakeKind::Offer:
            send_reply = true;
            reply_kind = Matching2HandshakeKind::Accept;
            reply_nonce = 0;
            break;
        case Matching2HandshakeKind::Accept:
            peer.sent_check = true;
            send_reply = true;
            reply_kind = Matching2HandshakeKind::Check;
            reply_nonce = peer.nonce;
            break;
        case Matching2HandshakeKind::Check:
            send_reply = true;
            reply_kind = Matching2HandshakeKind::CheckAck;
            reply_nonce = pkt.nonce;
            mark_active = true;
            break;
        case Matching2HandshakeKind::CheckAck:
            if (pkt.nonce == 0 || pkt.nonce == peer.nonce) {
                if (peer.last_check_send.time_since_epoch().count() != 0) {
                    const auto rtt = std::chrono::duration_cast<std::chrono::microseconds>(
                        std::chrono::steady_clock::now() - peer.last_check_send);
                    peer.ping_us = static_cast<u32>(std::min<u64>(
                        static_cast<u64>(std::max<s64>(0, rtt.count())),
                        std::numeric_limits<u32>::max()));
                    peer.last_check_send = {};
                }
                mark_active = true;
            }
            break;
        default:
            break;
        }
    }

    if (send_reply) {
        SendMatching2Handshake(*ctx, room_id, member_id, reply_kind, reply_nonce);
    }
    if (mark_active) {
        MarkMatching2PeerActive(*ctx, room_id, member_id, active_addr, active_port);
    }
}

void Matching2HandshakeThreadMain() {
    auto last_stun_ping = std::chrono::steady_clock::time_point{};
    while (!g_matching2_stop.load(std::memory_order_relaxed)) {
        Matching2HandshakePacket pkt{};
        u32 from_addr = 0;
        u16 from_port = 0;
        const int rc = Net::P2PMatching2RecvFrom(&pkt, sizeof(pkt), &from_addr, &from_port);
        if (rc == sizeof(pkt)) {
            HandleMatching2HandshakePacket(from_addr, from_port, pkt);
        }

        const auto now = std::chrono::steady_clock::now();
        const bool should_stun_ping = last_stun_ping.time_since_epoch().count() == 0 ||
                                      now - last_stun_ping >= kMatching2StunPingInterval;
        for (u32 id = 1; id <= ContextManager::kMaxContexts; ++id) {
            auto ctx = ContextManager::Instance().Get(static_cast<OrbisNpMatching2ContextId>(id));
            if (!ctx) {
                continue;
            }
            if (should_stun_ping) {
                SendMatching2StunPing(*ctx);
            }

            struct RetryItem {
                OrbisNpMatching2RoomMemberId member_id = 0;
                Matching2HandshakeKind kind = Matching2HandshakeKind::Offer;
                u64 nonce = 0;
            };
            OrbisNpMatching2RoomId room_id = 0;
            std::vector<OrbisNpMatching2RoomMemberId> timed_out_members;
            std::vector<RetryItem> retries;

            {
                std::lock_guard lock(ctx->mutex);
                if (ctx->room_id == 0) {
                    continue;
                }
                room_id = ctx->room_id;
                auto room_it = ctx->room_cache.find(room_id);
                if (room_it == ctx->room_cache.end()) {
                    continue;
                }
                for (auto& [member_id, peer] : ctx->peers) {
                    if (peer.status != kMatching2ConnPending || !peer.handshake_started) {
                        continue;
                    }
                    if (peer.last_send.time_since_epoch().count() != 0 &&
                        now - peer.last_send > kMatching2HandshakeTimeout) {
                        peer.status = kMatching2ConnInactive;
                        timed_out_members.push_back(member_id);
                        continue;
                    }
                    if (peer.last_send.time_since_epoch().count() == 0 ||
                        now - peer.last_send >= kMatching2HandshakeRetry) {
                        retries.push_back({member_id,
                                           peer.sent_check ? Matching2HandshakeKind::Check
                                                           : Matching2HandshakeKind::Offer,
                                           peer.sent_check ? peer.nonce : 0});
                    }
                }
            }

            for (const auto member_id : timed_out_members) {
                QueueMatching2SignalingEvent(*ctx, room_id, member_id,
                                             ORBIS_NP_MATCHING2_SIGNALING_EVENT_DEAD,
                                             ORBIS_NP_MATCHING2_SIGNALING_ERROR_TIMEOUT);
            }
            for (const auto& item : retries) {
                SendMatching2Handshake(*ctx, room_id, item.member_id, item.kind, item.nonce);
            }
        }
        if (should_stun_ping) {
            last_stun_ping = now;
        }

        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
}

} // namespace

bool SendMatching2StunPing(const ContextObject& ctx) {
    if (!NpSignaling::Stubs::Matching2Enabled()) {
        return false;
    }
    OrbisNpMatching2ContextId ctx_id = 0;
    Libraries::Np::OrbisNpOnlineId online_id{};
    {
        std::lock_guard lock(ctx.mutex);
        if (!ctx.started || ctx.online_id.data[0] == '\0') {
            return false;
        }
        ctx_id = ctx.ctx_id;
        online_id = ctx.online_id;
    }
    if (!NpSignaling::Stubs::EnsureTransport()) {
        return false;
    }

    const u32 server_addr = NpSignaling::Stubs::MmServerAddr();
    const u16 server_udp = NpSignaling::Stubs::MmServerUdpPort();
    if (server_addr == 0 || server_udp == 0) {
        return false;
    }

    Matching2StunPing ping{};
    ping.cmd = 0x01;
    std::memcpy(ping.online_id, online_id.data, ORBIS_NP_ONLINEID_MAX_LENGTH);
    ping.local_ip = NpSignaling::Stubs::AdvertisedAddr();

    const int rc =
        NpSignaling::Stubs::SignalingSendTo(&ping, sizeof(ping), server_addr, server_udp);
    LOG_DEBUG(Lib_NpMatching2,
              "Matching2 STUN ping: ctx={} online_id='{}' server={:#x}:{} local_ip={:#x} rc={}",
              ctx_id, OnlineIdToString(online_id), server_addr,
              Libraries::Net::sceNetNtohs(server_udp), ping.local_ip, rc);
    return rc >= 0;
}

void QueueMatching2SignalingEvent(ContextObject& ctx, OrbisNpMatching2RoomId room_id,
                                  OrbisNpMatching2RoomMemberId member_id,
                                  OrbisNpMatching2Event event, s32 error_code) {
    OrbisNpMatching2ContextId ctx_id = 0;
    {
        std::lock_guard lock(ctx.mutex);
        ctx_id = ctx.ctx_id;
    }
    PendingEvent ev{};
    ev.type = PendingEvent::SIGNALING_CB;
    ev.ctx_id = ctx_id;
    ev.fire_at = std::chrono::steady_clock::now();
    ev.room_id = room_id;
    ev.member_id = member_id;
    ev.sig_event = event;
    ev.error_code = error_code;
    ScheduleEvent(std::move(ev));
}

void StartMatching2PeerHandshake(ContextObject& ctx, OrbisNpMatching2RoomId room_id,
                                 OrbisNpMatching2RoomMemberId member_id) {
    {
        std::lock_guard lock(ctx.mutex);
        auto room_it = ctx.room_cache.find(room_id);
        if (room_it == ctx.room_cache.end() ||
            !ShouldConnectToPeer(room_it->second, ctx.my_member_id, member_id)) {
            return;
        }
        auto member_it = room_it->second.members.find(member_id);
        if (member_it == room_it->second.members.end()) {
            return;
        }

        PeerInfo& peer = ctx.peers[member_id];
        peer.member_id = member_id;
        if (peer.status == kMatching2ConnActive) {
            return;
        }
        if ((peer.addr == 0 || peer.port == 0) && member_it->second.addr != 0 &&
            member_it->second.port != 0) {
            peer.addr = member_it->second.addr;
            peer.port = member_it->second.port;
        }
        if (peer.online_id.data[0] == 0) {
            peer.online_id = member_it->second.np_id.handle;
        }
        peer.status = kMatching2ConnPending;
        peer.handshake_started = true;
        peer.sent_check = false;
        if (peer.nonce == 0) {
            peer.nonce =
                static_cast<u64>(std::chrono::steady_clock::now().time_since_epoch().count() ^
                                 (static_cast<u64>(ctx.ctx_id) << 48) ^
                                 (static_cast<u64>(member_id) << 16));
        }
    }

    Net::EnsureP2PTransport();
    SendMatching2Handshake(ctx, room_id, member_id, Matching2HandshakeKind::Offer, 0);
}

void StartMatching2SignalingForRoomPeers(ContextObject& ctx, OrbisNpMatching2RoomId room_id) {
    std::vector<OrbisNpMatching2RoomMemberId> members;
    {
        std::lock_guard lock(ctx.mutex);
        const auto room_it = ctx.room_cache.find(room_id);
        if (room_it == ctx.room_cache.end()) {
            return;
        }
        members.reserve(room_it->second.members.size());
        for (const auto& [member_id, member] : room_it->second.members) {
            members.push_back(member_id);
        }
    }
    for (const auto member_id : members) {
        StartMatching2PeerHandshake(ctx, room_id, member_id);
    }
}

void QueueMatching2DeadForRoomPeers(ContextObject& ctx, OrbisNpMatching2RoomId room_id,
                                    s32 error_code) {
    OrbisNpMatching2ContextId ctx_id = 0;
    std::vector<OrbisNpMatching2RoomMemberId> dead_members;
    {
        std::lock_guard lock(ctx.mutex);
        auto room_it = ctx.room_cache.find(room_id);
        if (room_it == ctx.room_cache.end()) {
            return;
        }
        ctx_id = ctx.ctx_id;
        for (const auto& [member_id, member] : room_it->second.members) {
            if (member_id == 0 || member_id == ctx.my_member_id) {
                continue;
            }
            auto peer_it = ctx.peers.find(member_id);
            if (peer_it != ctx.peers.end()) {
                peer_it->second.status = kMatching2ConnInactive;
                peer_it->second.handshake_started = false;
                peer_it->second.sent_check = false;
            }
            dead_members.push_back(member_id);
        }
    }

    for (const auto member_id : dead_members) {
        QueueMatching2SignalingEvent(ctx, room_id, member_id,
                                     ORBIS_NP_MATCHING2_SIGNALING_EVENT_DEAD, error_code);
        LOG_INFO(Lib_NpMatching2, "Matching2 signaling dead: ctx={} room={} member={} reason={:#x}",
                 ctx_id, room_id, member_id, static_cast<u32>(error_code));
    }
}

void StartMatching2HandshakeThread() {
    std::lock_guard lock(g_matching2_thread_mutex);
    if (g_matching2_thread.joinable()) {
        return;
    }
    g_matching2_stop.store(false, std::memory_order_relaxed);
    g_matching2_thread = std::thread(Matching2HandshakeThreadMain);
}

void StopMatching2HandshakeThread() {
    std::thread thread_to_join;
    {
        std::lock_guard lock(g_matching2_thread_mutex);
        g_matching2_stop.store(true, std::memory_order_relaxed);
        thread_to_join = std::move(g_matching2_thread);
    }
    if (thread_to_join.joinable()) {
        thread_to_join.join();
    }
}

u32 GetRoomPingUs(const ContextObject& ctx, OrbisNpMatching2RoomId roomId) {
    std::lock_guard lock(ctx.mutex);
    return GetRoomPingUsLocked(ctx, roomId);
}

void* BuildSignalingGetPingInfoPayload(ContextObject& ctx, CallbackPayload& p,
                                       OrbisNpMatching2RoomId roomId) {
    std::lock_guard lock(ctx.mutex);
    p.Reset();

    const auto room_it = ctx.room_cache.find(roomId);
    p.ping_info_response = std::make_unique<OrbisNpMatching2SignalingGetPingInfoResponse>();
    auto& out = *p.ping_info_response;
    out = {};
    if (room_it != ctx.room_cache.end()) {
        out.serverId = room_it->second.server_id;
        out.worldId = room_it->second.world_id;
        out.roomId = room_it->second.room_id;
    } else {
        out.serverId = ctx.server_id;
        out.worldId = ctx.world_id;
        out.roomId = roomId;
    }
    out.rtt = GetRoomPingUsLocked(ctx, roomId);

    p.request_data = p.ping_info_response.get();
    return p.request_data;
}

s32 FillMatching2ConnectionInfo(const ContextObject& ctx, OrbisNpMatching2RoomId roomId,
                                OrbisNpMatching2RoomMemberId memberId, u32 infoType, void* connInfo,
                                bool a_variant) {
    if (!connInfo) {
        LOG_ERROR(Lib_NpMatching2, "connInfo null");
        return ORBIS_NP_MATCHING2_ERROR_INVALID_ARGUMENT;
    }

    std::lock_guard lock(ctx.mutex);
    const auto room_it = ctx.room_cache.find(roomId);
    if (room_it == ctx.room_cache.end()) {
        LOG_INFO(Lib_NpMatching2, "room={} not cached for connection info", roomId);
        if (a_variant) {
            *static_cast<OrbisNpMatching2SignalingConnectionInfoA*>(connInfo) = {};
        } else {
            *static_cast<OrbisNpMatching2SignalingConnectionInfo*>(connInfo) = {};
        }
        return ORBIS_OK;
    }

    const auto member_it = room_it->second.members.find(memberId);
    const MemberCache* member =
        member_it != room_it->second.members.end() ? &member_it->second : nullptr;
    const auto peer_it = ctx.peers.find(memberId);
    const PeerInfo* peer = peer_it != ctx.peers.end() ? &peer_it->second : nullptr;

    if (a_variant) {
        auto* out = static_cast<OrbisNpMatching2SignalingConnectionInfoA*>(connInfo);
        *out = {};
        switch (infoType) {
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_RTT:
            out->rtt = peer ? peer->ping_us : 0;
            break;
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_BANDWIDTH:
            out->bandwidth = 0;
            break;
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_PEER_ADDR:
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_MAPPED_ADDR:
            if (peer) {
                out->address.addr = peer->addr;
                out->address.port = peer->port;
            } else if (member) {
                out->address.addr = member->addr;
                out->address.port = member->port;
            }
            break;
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_PACKET_LOSS:
            out->packetLoss = 0;
            break;
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_PEER_ADDRESS_A:
            if (member) {
                out->peerAddrA.accountId = member->account_id;
                out->peerAddrA.platform = member->platform;
            }
            break;
        default:
            LOG_WARNING(Lib_NpMatching2, "unsupported connection info A type={}", infoType);
            return ORBIS_NP_MATCHING2_SIGNALING_ERROR_INVALID_ARGUMENT;
        }
    } else {
        auto* out = static_cast<OrbisNpMatching2SignalingConnectionInfo*>(connInfo);
        *out = {};
        switch (infoType) {
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_RTT:
            out->rtt = peer ? peer->ping_us : 0;
            break;
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_BANDWIDTH:
            out->bandwidth = 0;
            break;
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_PEER_NP_ID:
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_PEER_NPID:
            if (member) {
                out->npId = member->np_id;
            }
            break;
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_PEER_ADDR:
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_MAPPED_ADDR:
            if (peer) {
                out->address.addr = peer->addr;
                out->address.port = peer->port;
            } else if (member) {
                out->address.addr = member->addr;
                out->address.port = member->port;
            }
            break;
        case ORBIS_NP_MATCHING2_SIGNALING_CONN_INFO_PACKET_LOSS:
            out->packetLoss = 0;
            break;
        default:
            LOG_WARNING(Lib_NpMatching2, "unsupported connection info type={}", infoType);
            return ORBIS_NP_MATCHING2_SIGNALING_ERROR_INVALID_ARGUMENT;
        }
    }

    LOG_INFO(Lib_NpMatching2, "connection info{}: ctx={} room={} member={} type={} rtt={}",
             a_variant ? "A" : "", ctx.ctx_id, roomId, memberId, infoType,
             peer ? peer->ping_us : 0);
    return ORBIS_OK;
}

} // namespace Libraries::Np::NpMatching2
