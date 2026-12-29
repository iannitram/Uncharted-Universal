// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Pure-Java InputDevice classifier distinguishing gamepads, touchscreens, and physical alphabetic hardware keyboards.
// How it fits: Imported from Universal-Lib (#84) and used by Home.java / Screen.java for controller focus and keyboard detection.
// What to read next: android/apk/java/org/uncharted/universal/Home.java and android/apk/src/gamepad.rs.
package org.uncharted.universal;

import android.view.InputDevice;

/**
 * Classifies Android {@link InputDevice} instances into gamepad, touch, or physical
 * hardware keyboard roles without pulling in native dependencies.
 */
final class InputClassifier {
    private InputClassifier() {}

    /** Returns true if the device exposes gamepad or joystick button/axis sources. */
    static boolean isGamepad(InputDevice device) {
        if (device == null || device.isVirtual()) {
            return false;
        }
        int sources = device.getSources();
        return (sources & InputDevice.SOURCE_GAMEPAD) == InputDevice.SOURCE_GAMEPAD
                || (sources & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK;
    }

    /** Returns true if the device is a touchscreen pointer source. */
    static boolean isTouchscreen(InputDevice device) {
        if (device == null) {
            return false;
        }
        return (device.getSources() & InputDevice.SOURCE_TOUCHSCREEN)
                == InputDevice.SOURCE_TOUCHSCREEN;
    }

    /**
     * Returns true if the device is a non-virtual physical keyboard with full alphabetic keys
     * (excluding pure D-pad/TV remotes and soft IME keyboards).
     */
    static boolean isPhysicalAlphabeticKeyboard(InputDevice device) {
        if (device == null || device.isVirtual()) {
            return false;
        }
        int sources = device.getSources();
        boolean isKeyboard = (sources & InputDevice.SOURCE_KEYBOARD) == InputDevice.SOURCE_KEYBOARD;
        return isKeyboard && device.getKeyboardType() == InputDevice.KEYBOARD_TYPE_ALPHABETIC;
    }

    /** Normalizes virtual/synthetic negative device IDs to 0 (PA6). */
    static int normalizeDeviceId(int deviceId) {
        return deviceId < 0 ? 0 : deviceId;
    }
}
