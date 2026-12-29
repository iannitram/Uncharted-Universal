// Teaching guide — What it does: Owns the window.
// How it fits: Called by CLI/launcher/build entry points; coordinates with standard library / OS primitives.
// What to read next: apple/build_ios.sh and crates/runtime/src/memory/apple.rs.
import SaveRelayC
import UIKit

/// Owns the window. The class name is fixed with @objc so Info.plist can name it whatever the module
/// is called in each of the three apps.
@objc(SceneDelegate)
final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession,
               options connectionOptions: UIScene.ConnectionOptions) {
        guard let windowScene = scene as? UIWindowScene else { return }
        let window = UIWindow(windowScene: windowScene)
        let navigation = UINavigationController(rootViewController: TitleViewController(game: GameConfig.current))
        navigation.isNavigationBarHidden = true
        window.rootViewController = navigation
        window.makeKeyAndVisible()
        self.window = window
    }

    func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {
        guard let url = URLContexts.first?.url else { return }
        let redirect = url.absoluteString
        DispatchQueue.global(qos: .userInitiated).async {
            redirect.withCString { ptr in
                if let result = save_relay_sign_in_finish(ptr) {
                    save_relay_free(result)
                }
            }
        }
    }
}
