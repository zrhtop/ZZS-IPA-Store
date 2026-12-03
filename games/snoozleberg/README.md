# Snoozleberg publication

The b6 IPA fixes the b5 host's missing iOS 27 UIScene lifecycle. It declares an application-window scene, supplies a stable Objective-C scene delegate class, and creates UIWindow with its UIWindowScene. The source native fix is in the repair chat's b6 source bundle. All game, cheat, runtime and original icon bytes remain unchanged from b5.

The workflow verifies the hash-locked device IPA and actual scene manifest/delegate before using the existing built-in Actions token to create its new versioned release, verify the uploaded bytes, update only this app, and dispatch the existing Pages workflow. No old release or asset is overwritten or deleted.

The iPhone 16 Pro Max / iOS 27.0.1 / LiveContainer environment has NOT been tested on hardware; publication does not imply hardware launch success. The user explicitly requested b6 publication before that confirmation.
