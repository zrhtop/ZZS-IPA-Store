# Snoozleberg b5 publication

This directory stages the already compiled and browser-tested IPA for publication through the repository's existing built-in Actions token, not a PAT. The workflow verifies its fixed SHA-256 and real device metadata before creating the new b5 release. The original b4 release, author attribution and existing icon URL remain unchanged.

The root game flag is switched through a separate SWF8 bridge; all nine original SWF versions/stages and all non-target leaf tags are preserved. There are 17 targeted action replacements. Switching no longer reloads the game. Native arm64 build and browser/Ruffle validation passed; no iPhone/iPad hardware validation or full natural playthrough is claimed.

The native host was reconstructed because no b4 Swift project was supplied. The original game's internal assets/UI and the b4 icons/runtime are retained. The full native and ActionScript source/recompilation bundle was delivered alongside this IPA in the originating repair chat.

`python3 games/snoozleberg/publish.py --verify-only` performs a read-only audit. Publication is restricted to the main workflow, creates only the new b5 release, verifies uploaded bytes, merges only this app's new version and description into the latest source, runs all source tests, then dispatches the existing `publish.yml`. Existing release assets are never overwritten.
