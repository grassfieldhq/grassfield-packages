# Grassfield packages — Current State
Last updated: 2026-12-30

## Done
- Repository created (private) with README, LICENSE (MIT), CLAUDE.md and this file.
- 2026-10-27 (cloud session, branch claude/pensive-thompson-fhk5um, owner brief "Grassfield Store", step 0, docs only): the
  repository's second role, the Store catalog Grassfield edits, added to README.md and CLAUDE.md. Its contract is grassfield
  ADR-0037 (Proposed, grassfieldhq/grassfield PR #15; this repository's PR #1): `grassfield-catalog.v1.json` + `.sig` + `catalog/<sha256>.png` in each
  channel's snapshot beside the repository, signed with the repository's key, verified by the Store like the release notes
  (ADR-0033 d.8). No code here before the opus PASS of ADR-0037.
- 2026-10-27, after the first opus review (FAIL, 3 MAJOR, in grassfield PR #15): the publication of both repositories' files
  is one serialized publisher per channel, building from the current snapshot, never backwards, with a conditional pointer
  write (MAJOR 3; ADR-0033 h.2 amended in grassfield PR #15); publishers' icons for apps without metadata (owner, ST10) with
  their licence and origin, needs legal review; CI refuses recipes that sync. README and CLAUDE.md updated.
- 2026-10-27, after the opus counter-review (FAIL, 1 MAJOR on grassfield's side, in grassfield PR #15): each publishing run
  publishes the latest state (the newest release built for the channel, the catalog of `main`'s head), since GitHub cancels
  a waiting run in a concurrency group when a newer one queues and each tag is built once; CI also refuses a `repo` app whose
  package owns no application entry (ADR-0037 SD1). README and CLAUDE.md updated. The owner's working rule of 2026-10-27
  (decisions taken in the session under "macOS first, no technical step for the user", recorded in ADR-0037 as SD rows;
  legal, publication, keys, secrets, root rights, security rules, money and irreversible actions still asked) applies here
  too; CLAUDE.md's "Decisions" line is unchanged until the owner amends it.
- 2026-10-27, branch `claude/software-update-step1` (Software Update step 1b, the infrastructure of grassfield ADR-0033,
  whose client is grassfield PR #16): PR #3 to main; nothing published, no secret, no tag, no release.
  - `keyring/`: grassfield-keyring, files in `/usr/share/grassfield/pacman-keyring/`, populate-from only with keys and only
    while `/etc/pacman.d/grassfield.conf` exists, `pre_remove` deletes its trusted keys; NO KEY until O11 (empty files).
  - `build/pacman.conf`: Omarchy's stable mirror (Hyprland 0.56.2-4, quickshell 0.3.2-1, Qt 6.11.2, KF6 6.31 in [extra]).
  - `scripts/build-channel.sh`: one tag built once with grassfield's own PKGBUILD:
    - grassfield-keyring is built first, and once per version;
    - names and `replaces=` are checked; packages, databases and notes are signed with throwaway keys only (it refuses
      to start beside the project's key);
    - it writes the release build `releases/<channel>/<version>/`: a database of the release alone, and notes with the
      channel's earlier releases from the tag's own tags;
    - the channel tree is written by the one publisher, `tools/publish.py --releases`; then the build record.
  - The other scripts:
    - `notes.py`;
    - `check-tree.sh`: `--trusted` checks signatures as a client does; `--keyring-src` checks the keyring byte for
      byte; manifests; a release build holding nothing else;
    - `sign-release.sh`: `prepare` without the key, `sign` with gpg only;
    - `keyring-check.sh`: grassfield-keyring against `keyring/`, the whole package;
    - `rollback.sh`: the newer release builds withdrawn, then `tools/publish.py --rollback-to`;
    - `snapshot.py`: reads the pointer;
    - `view.sh`, `serve.py`.
  - Publication: the one serialized publisher per channel is `tools/publish.py` and `publish.yml` (ADR-0037 g), merged
    from PR #2.
    - This branch merged main (6b6a755, integrator decision) and made it the only writer of snapshots.
    - It added ADR-0033 h.2's deliberate rollback to the publisher (`--rollback-to`, 2 unit tests).
    - It extended `publish.yml` to package snapshots: it starts when the build workflow completes, and reads the
      release builds from `releases/<channel>/`.
    - This branch's own earlier `publish.yml` (rebuilt each tag at publication) and `newest-release.sh` are gone.
  - `.github/workflows/build.yml` (actions pinned to commit SHAs; not run: no deploy key exists, and nothing may be
    published). On demand, a tag or a pkgrel rebuild:
    - build: a throwaway key, check-tree, the artifact;
    - test: `smoke.sh`;
    - release, `if: false`, per channel in `publish-<channel>`:
      - exact-key lookups;
      - prepare in a container without the key or network;
      - sign in a container with the key, gpg only, no network;
      - check without the key (`check-tree --trusted --keyring-src keyring/`);
      - upload under `releases/`, the database last, never replacing a stored release build.
    - `poll` (off until `GRASSFIELD_TAG_POLL=on`) and `watch-hyprland` (the toolkit watch, daily since 2026-11-08: ABI stamp, quickshell, qt6-base against Omarchy stable and rc).
  - Integrator reviews:
    - Opus review of e373590: FAIL (B1, M1-M5, minors), all addressed (comment 6439709205).
    - Counter-review of a0a1cad: FAIL (one MAJOR left, M1: repo-add evaluates .PKGINFO lines, and ran where the key was;
      minors 1-4), addressed in 620e487..08a6677:
      - signing in two steps and three containers;
      - a crafted-package test;
      - head-object lookups;
      - the keyring compared with `keyring/`;
      - checks counted by the tests themselves.
    - The unification after PR #2's merge (comment 6440650953): 6b6a755..d7a6d2e.
    - PR #4's merge (b4032fb, the publisher checks every signature before use): 9520c98, 9a87253.
    - Counter-review of 9a87253: no BLOCKER or MAJOR in the code; FAIL because nothing at the head was run and recorded.
      Minors 1-3 fixed in d844f07..7744988:
      - the publisher checks the rollback's snapshot id;
      - the keyring is compared with `keyring/` as a whole package;
      - a refused rollback withdraws nothing.
    - Counter-review of 627e70e: minors 1-3 FIXED; new MINOR (a symbolic link passed keyring-check as an empty file)
      fixed in e995289. Every test below was run at e995289 and its output is recorded.
  - Tests at e995289 (outputs, commands and commits in `docs/evidence/step1b-2026-10-27/`; grassfield main ae121e8):
    - `tests/run-in-container.sh`: `Ran 52 tests … OK`, nothing skipped;
    - `tests/release-build.sh`: exit 0, 34 checks, 0 failures;
    - `tests/e2e.sh`, the REAL packages built four times (1.0.0, 1.0.1, 1.0.1 pkgrel 4, 1.1.0-beta1): exit 0, 44
      checks, 0 failures;
    - `ci-path.sh`, with `keyring/` as after O11: exit 0, 23 checks, 0 failures;
    - `tests/smoke.sh` on its two builds: exit 0, 6 checks, 0 failures each;
    - gitleaks on origin/main..HEAD and the tree: no leaks found; GitHub's `check` job green on each push.
  - The first clean builds found two gaps in grassfield's PKGBUILD makedepends, fixed in grassfield #16 (8509be8, 0338116).

- 2026-10-27, Grassfield Store step 1 (this repository's half; ADR-0037 passed opus review, grassfield b8e97aa, this repository
  c14b14a), branch claude/pensive-thompson-fhk5um from main:
  - `catalog/`: categories (9), the Discover section, 13 apps (8 Arch packages, 2 `[omarchy]` packages, 3 Omarchy setups:
    Firefox, Steam, Heroic), the pinned Omarchy release (v4.0.4, c668141); our texts in English and French; no icon yet.
  - `tools/catalog.py`: every rule of ADR-0037 g (format, lengths, plain text, patterns of e.5, cross-references), the
    sources' own rules (file names, icons as PNG within 256 KiB and 512x512 with licence, origin and the legal-review mark),
    `check-env` against facts (the repository and package of each app on Omarchy's stable mirror, an application entry for
    each package (SD1), the desktop id among its entries, the AppStream id spelled as AppStream spells it, recipes present in
    the pinned release with a case for each argument, never syncing nor downloading code through anything they call or
    source, Flathub ids), a deterministic build (`generated` from the serial), signing, and the Store's verification
    (gpgv, VALIDSIG's argument 10 in grassfield-trusted, not in grassfield-revoked, channel, serial, icon hashes).
  - `tools/catalog-facts.sh`: the facts, in a throwaway Arch container on Omarchy's stable configuration (the AppStream
    package checked by `pacman-key --verify`).
  - `tools/publish.py`: one publisher per channel that publishes the latest state, builds from the current snapshot, never
    goes backwards, uploads immutable names once and writes the pointer by compare-and-swap; `LocalStore` only (the
    bucket's backend waits for the host, O8); disabled in CI.
  - `.github/workflows/catalog.yml`: tests, checks, both channels built, signed with a throwaway key and verified, kept as
    an artifact 7 days; the publish job `if: false`, no secret. Actions pinned by commit.
  - Carried into step 3 (integrator, PASS of step 0): SD2's sheet keeps "Action: <id>" and the helper's path under the
    plain words; the helper's `install` applies SD1's app-entry rule too, or the gap is accepted in writing.
- 2026-10-27, after the opus review of step 1 (FAIL, 1 MAJOR and 10 minors, PR #2):
  - MAJOR: every language of a web app's `name` follows the web-app name rule (1 to 64 characters, no `/`, no leading `.`,
    no control or format character), tested through `validate_catalog`.
  - Plain text refuses format characters (zero-width, BOM, soft hyphen), U+2028/2029 and markup (`<`, `>`, `&entity;`);
    URLs are parsed (a valid lower-case host, no user information, a valid port); keyring lists are read whatever their
    case and spacing; malformed types are problems, never crashes, and the command line ends in one line, exit 2.
  - Recipes: any `-y` cluster or `--refresh`/`--sysupgrade` on pacman, yay or paru, a `yay` without an operation, `git
    clone`, `makepkg`, `yay -G`/`-B`, and an AUR build (`omarchy-pkg-aur-add` or `yay -S` of a name no repository serves, or
    known only at run time). The 63 recipes of the pinned release: still the 4 the ADR names refused.
  - Publisher: the catalog must pass the Store's own checks for the channel first (`--keyring-dir`; signature, rules,
    icons); the decision is on a content hash (serial and build time aside) recorded as `catalogContent`, so a rebuilt
    catalog is nothing new; only the icons the signed file lists are uploaded.
  - `.github/workflows/publish.yml`: the publishing job in its own workflow (push to main only, `if: false`, a failing first
    step, a protected `publish-<channel>` environment per ADR-0033 b.7, one concurrency group per channel, never cancelled
    in progress, main's head checked out when the run starts, no secret); `catalog.yml` has the check job only.
  - Tests: truncated catalog and `.sig`, empty and missing `.sig`, a signer absent from the keyring, an oversize file.
  - Category names made neutral (minor 10): "Graphics" / « Graphisme », "Photos and Video" / « Photos et vidéo », "Music and
    Audio" / « Musique et audio », "Development" / « Développement ».

- 2026-10-27, step 1 merged after the opus counter-review's PASS (main b76bebe). The follow-up the integrator asked for
  before publishing is ever enabled (branch claude/pensive-thompson-fhk5um restarted from main, its own PR):
  - Keyring lists fail closed: a line that is not a fingerprint (grouped, `0x`, a trailing comment) makes the whole list
    unreadable, so nothing signed is used; a signature file with two signers is refused, as the Store refuses it.
  - Recipes are read as shell: continuations joined, quotes removed, every command found after its wrappers (`sudo -u x`,
    `env`, `command`, `exec`, `timeout`...), and quoted text and `-c` arguments read as commands too. A bare `paru`, `git -C
    d clone/pull/fetch` and the language installers (mise except its read-only commands, npm, npx, pipx, pip, cargo, uv,
    go, gem) now count. Over the 63 recipes of v4.0.4, 11 are refused (4 before): Hermes (through `mise`), T3 Code,
    the preinstalls and Helix reach `omarchy-install-hermes-cli` or `omarchy-mise-install` through what they call. The
    three setups the catalog names still pass (`check-env: ok`).
  - The publisher checks every file of a release (databases, notes, packages) with gpgv against the keyring before
    uploading anything; `--keyring-dir` is required.
  - A deeply nested JSON file is a one-line problem (RecursionError), never a traceback.
  - `publish.yml` and STATE name the owner's step: create and protect the `publish-<channel>` environments before
    `if: false` is removed (GitHub creates a missing one unprotected).
  - After the review of ed69656 (FAIL, the recipe check did not fail closed), the integrator's decision: the pins are the
    control. `catalog/omarchy.lock` records the SHA-256 of every Omarchy file the setups run or read (43 for v4.0.4's
    browser, Steam and Heroic setups, written by `catalog.py pin` in a throwaway container against the checkout at
    c668141); check-env refuses any file that differs, is missing or is not pinned. The scan is the second line, rewritten
    as a shell reader that fails closed (comments and heredoc bodies apart, `$(...)`, backquotes, process substitutions,
    arithmetic, `[[ ]]`, `case` patterns and arrays read as the shell reads them): it refuses text it cannot read, `eval`,
    a script read from a pipe or a heredoc, a command made by a substitution, an Omarchy command named at run time,
    pacman's options known only at run time, `-U`, the starts of `--refresh`/`--sysupgrade`, aria2c, rsync, flatpak and
    their kin, `git submodule`, an interpreter's network code; a variable set only to literal text is resolved (`pm=pacman;
    $pm -Sy` is a sync); one it cannot resolve is printed by pin for the person reading ("read: …", 4 for v4.0.4). Over
    Omarchy v4.0.4's 63 recipes, 22 are refused; the catalog's three setups pass. The publisher verifies a release's
    signatures before bsdtar reads its database.
  - **The 43 pinned files still need a person's reading** (the pin says nobody changed them, not that they are safe): the
    owner's or the integrator's, before publishing is enabled.
  - Parity with grassfield PR #21's review: a `.sig` that is a signed message of its own (PLAINTEXT) is refused;
    `catalog-facts.sh` checks Arch's AppStream package with gpg on a copy of pacman's keyring (one good detached signature,
    TRUST_FULLY or TRUST_ULTIMATE, the key not disabled) instead of `pacman-key --verify`, whose exit code is 0 for any key
    of the keyring, trusted or not (grassfield ADR-0037 S19). Arch's real package passes it (1604 components read).

- 2026-10-27, PR #4 merged with PASS (b4032fb). The five MINORs its merge comment left, before publishing is enabled
  (branch restarted from main, its own PR):
  1. The closure: Omarchy's other names for its folder (`$OMARCHY_INSTALL`, `/usr/share/omarchy/`,
     `~/.local/share/omarchy/`, `$HOME/.local/share/omarchy/`) are followed; the scan refuses an Omarchy command or a
     sourced file the closure did not follow (a split name like `"omar""chy-x"` or `omar\chy-x`, a path with a variable
     segment, a file outside Omarchy's folder).
  2. A backslash at a line's end joins the lines with nothing, as bash does (`pac\<newline>man -Sy` is a sync).
  3. `gum ... -- COMMAND`, `systemd-run`, `runuser`, `chroot`, `unshare` and `watch` are read as wrappers; pacman's
     arguments made by a substitution (`pacman -S $(cat list)`) are refused; from an array or the script's own arguments
     (`"${pkgs[@]}"`, `"$@"`), a note for the person reading.
  4. `pin` reads the checkout's commit from `.git` or `.commit` (as catalog-facts.sh does) and refuses when neither
     names the lock's commit.
  5. The comment says what the scan does with a command named by a variable: resolved, or listed, not refused.
  The pin step on v4.0.4 in a throwaway container: `nothing changed` (the same 43 files), 7 notes to read.
- 2026-10-27, Grassfield Store step 2 (this repository's half, branch `claude/pensive-thompson-fhk5um` restarted from main
  b0e8494; grassfield's half is the Store's UI):
  - The catalog: four sections after Discover (`create` 20, `work` 30, `play` 40, `develop` 50), each with a hero, cards
    and rows in our own words, English and French; ten apps from [extra] (darktable, Rnote, KeePassXC, Signal, Foliate,
    0 A.D., SuperTuxKart, Godot, Meld, DBeaver), each with its categories. No icon, no publisher's text.
  - The two gaps of PR #5's merge comment, in the scan behind the pins:
    1. A file run by a shell (`bash "$OMARCHY_PATH/install/missing.sh"`, `sh -e "$OMARCHY_PATH/$h/run.sh"`) or by its
       path (`"$OMARCHY_PATH/install/x.sh"`, a path made at run time) is refused unless the closure pinned it; a shell's
       options are read (`-ec TEXT` is read as text, `-o pipefail FILE` runs FILE, `-s` and `-` read the input).
    2. An argument that names a package manager or a downloader, literally or through a variable set only to literal text,
       is refused when the command it is handed to is not one the scan knows (`firejail`, `strace`, `bwrap`, `parallel`,
       `systemd-inhibit`...); commands that take a name as data (`echo`, `pgrep`, `chmod`, Omarchy's package helpers) are
       listed. A plain variable as pacman's argument (`"$pkg"`, which could be `-y`) is a note for the person reading.
  - Evidence: the pin step on v4.0.4 (c668141) in a copy of `catalog/`: `nothing changed`, exit 0, the lock byte for byte
    the same, 10 notes (the 7 before and three `pacman -Q "$pkg"` in `omarchy-pkg-add`, `omarchy-pkg-aur-add` and
    `omarchy-pkg-missing`, queries over `for pkg in "$@"`).
- 2026-10-27, PR #6 merged with PASS (1b51303). The two scan gaps its merge comment left (branch restarted from main, its
  own PR):
  1. A file run by a relative or foreign path (`cd "$OMARCHY_PATH/install" && ./hidden.sh`, `/tmp/x.sh`) is refused;
     programs in the system's folders are still judged by name. A `PATH` assignment (a prefix, `env PATH=`, `export
     PATH=`) naming a folder other than the system's, `$OMARCHY_PATH/bin` and `$PATH` is refused, an empty entry (the
     current folder) too.
  2. A variable or a substitution the scan cannot resolve, handed whole to a command it does not know, is a note
     (`pm=$(command -v pacman); firejail $pm -Sy`, `firejail "$pm"` with `pm` never set, `gum spin --title t $pm -Sy`
     without `--`, which is now read like any other command). Not noted: calls to Omarchy's commands and to the closure's
     own shell functions (read where they are written; one that runs its arguments has its note there) and commands that
     take values as data (`NAMES_AS_DATA`, now with `jq`, `head`, `kill`, `exit`...). A literal name after a variable
     prefix (`"$d/pacman"`) is refused like a literal one.
  The scan on v4.0.4 (c668141): the six setups pass; 19 notes (the 10 before, and 9 new: `sed`, `ffmpeg`, `yt-dlp`,
  `quickshell` and `qs` handed a variable in the browser, monitor and shell helpers).
- 2026-10-27, branch `claude/grassfield-software-update-dj2bvt` (the follow-up of grassfield PR #24, grassfield ADR-0033 O22:
  grassfield-desktop depends on grassfield-keyring; integrator review of grassfield #24's 532fb8f):
  - `scripts/build-channel.sh` refuses a release whose grassfield-desktop `.PKGINFO` lacks `depend = grassfield-keyring`
    (a grassfield ref from before #24), and `scripts/check-tree.sh` refuses a set whose database's grassfield-desktop does
    not depend on it (the CI build check and the release job's third container);
  - `keyring/grassfield-keyring.install`: `pre_remove` reads a last line without its newline too (`|| [ -n "$fpr" ]`), or,
    after O11, that key would stay trusted after removal; grassfield-keyring 20261027-2 (pkgrel 2: a changed install
    script); `build-channel.sh` reuses a built keyring only while it is still `keyring/`'s, the whole package
    (`keyring-check.sh`, no longer the three files only), so such a change without a new pkgrel stops the build;
  - `tests/e2e.sh` and `tests/smoke.sh`: the client names grassfield-desktop, -compositor and -icons only, and gets
    grassfield-keyring "Installed as a dependency for another package"; `tests/release-build.sh` reads the keyring's
    version from `keyring/PKGBUILD`, its fake grassfield-desktop depends on the keyring, and it checks the refusal and the
    install script's last line.
  - Evidence: `docs/evidence/o22-2026-10-27/`.
- Carried to grassfield's install step (the Store app, step 3; integrator, PR #4): the pins cover the reviewed release in
  CI only, so before running a setup the Store refuses it when the installed Omarchy differs from the pinned release, with
  a plain message.
- 2026-10-28, Grassfield Store step 3b1 (this repository's half; branch `claude/pensive-thompson-fhk5um` restarted from main
  afe089c after grassfield PR #30's merge; grassfield's half is grassfieldhq/grassfield PR #34, ADR-0037 g amended there):
  - The catalog publishes the release and the pins (`"omarchy": {"tag", "commit", "files"}`, read from `omarchy.lock`), so
    the Store can refuse a setup when the installed Omarchy differs from them (the note carried from PR #4 above).
    `validate_catalog` requires the object when the catalog has a setup, with both of its recipes pinned (`bin/<name>`),
    a tag like v4.0.4, a 40-digit commit, 1 to 512 relative paths without `.` or `..` segments and their SHA-256;
    `catalog.py pin` does not check it (it writes the pins).
  - The scan gap of PR #7's merge (task 31): the command `find -exec`, `-execdir`, `-ok` or `-okdir` runs is read as a
    command (a lone `\;`, `';'` or `";"` is find's terminator, not the shell's separator), the files `find` finds, run or
    handed to a shell, are refused, and so is `run-parts` (except `--test` and `--list`).
  - The validation patterns end with `\Z`: `$` also matched before a final line feed, so a package name, a recipe or an
    argument ending with one passed CI (grassfield's Store already validates the catalog with `\A…\z`; its two package
    name checks and its operation id check used `^…$` and are fixed in its half of this step).
  - Tests: `tests/run-in-container.sh`: 58 tests, OK (Rules.test_omarchy, Rules.test_no_line_end_after_a_token,
    Recipes.test_what_pr_7s_merge_left new; each of the three scan changes reverted alone fails the new test). The three
    setups of Omarchy 4.0.4 still pass the scan, and their 43 pins match (`find -exec rm -rf -- {} +` in
    `install/helpers/browser-policy.sh` is read and accepted).
  - The integrator's review of PR #10 (opus, FAIL, one MAJOR): the find rule read only the first word after `-exec`, so a
    wrapper in front of `{}` (`sudo`, `env`, `setsid`, `nohup`, `timeout 9`, `uwsm-app --`, `busybox sh`), a `+` that does
    not follow `{}` (`-exec sh -c '"$1"' + {} \;`) and `run-parts -a --list DIR` passed. Now an action handed `{}` must
    be, after its wrappers, one of FIND_HANDS (commands that copy, move, remove, change or read a file: rm, cp, chmod...),
    else it is refused; what it runs is still read as a command; `+` ends it only right after `{}`; `run-parts` is
    accepted only as exactly `--list DIR` or `--test DIR`. Tests: `tests/run-in-container.sh`: 58 tests, OK (each case of
    the review, and Omarchy's own `find "$dir" ... -exec rm -rf -- {} +`, in Recipes.test_what_pr_7s_merge_left); 6
    mutants of the rule (the first word only, no unwrapping, `+` anywhere, run-parts' old test, `sh` among FIND_HANDS,
    what a refused action runs not read) each fail it. The CI check job replayed in a throwaway container: `validate:
    ok`, the facts (15848 packages, 51 entries, 1604 AppStream components), `check-env: ok`, 43 pins.
  - The integrator's re-review of 91e7c66 (opus, FAIL, one MAJOR in the same class): the wrapper tables missed options
    that take an argument (`env -a`/`--argv0`, `xargs -E`, `sudo --prompt`, doas's `-a`, run0's `--description`), so
    the scan read that argument as the command (`-exec env -a rm bash {} \;` passed and ran the file; outside find,
    `env -a rm bash "$OMARCHY_PATH/hidden/run.sh"` too). Now each wrapper lists its options that take an argument and its
    flags; any other option is refused ("an option the scan does not know"), which also refuses those that run a command
    string of their own (`env -S`, `flock -c`, `runuser -c`, `sudo -s`/`-i`); `--opt=value` and grouped flags (`-nl`)
    are read. A find action handed `{}` runs no wrapper at all: its first word is one of FIND_HANDS. Tests: 58 OK (each
    case of the re-review with each of -exec, -execdir, -ok and -okdir; the outside-find case; nine unknown options
    refused; every wrapper form of Omarchy v4.0.4's files still read); 6 mutants of the change (an unknown option
    skipped, find unwrapping again, env's `-a` unlisted, timeout's `--kill-after` unlisted, no grouped flags, no `=`
    form) each fail them. The six recipes of the three setups pass the scan against the Omarchy 4.0.4 checkout and the
    43 pins match (catalog.recipe_problems and pin_problems, facts of 2026-10-27); the full CI replay could not fetch
    Omarchy's mirror (`extra.files` too slow, three tries), and with the facts of 2026-10-27 check-env reports only the 10
    catalog apps added since those facts were made.
  - Merged: grassfield #34 as d4332ab, this repository's PR #10 as 4adc276 (opus PASS on 9dee19e).
- 2026-10-28, follow-up of PR #10's merge (branch `claude/pensive-thompson-fhk5um` restarted from main 4adc276): the
  integrator's merge note (on grassfield #34): outside find, a command the scan does not know, handed a shell and a
  script, passed with no note (`chrt -f 1 bash "$OMARCHY_PATH/hidden/run.sh"`, `firejail bash …`); it predates PR #10.
  - A command the scan does not know (`runs_what_it_is_handed`: not one it reads its own way, not Omarchy's, not one that
    takes names as data) may run what it is handed. A shell or an interpreter there, by its name or a system folder's
    path, with words after it, is read as a command from that word on (`chrt -f 1 bash x.sh` is judged as `bash x.sh`, a
    `-c` text is read). Refused among its words: a file of Omarchy's the closure did not pin (one the release lacks), an
    Omarchy command the release lacks, a word with a script's suffix (`.sh`, `.py`, `.pl`, `.js`, `.lua`...) outside
    the pins. One of Omarchy's folders is a note ("its files are not pinned"). Its other words (a path in the home folder,
    a device) are data the scan cannot tell from a program: refusing every path there would refuse Omarchy's own `sed`,
    `mount` and function calls (the survey below).
  - Found on the way, the same class: an interpreter's own script was never judged (`python3 /tmp/x.py`, `perl ./x.pl`
    passed). Its first operand, after the options that take an argument (`-W`, `-X`, `-I`, `-r`), is now judged against
    the pins like a shell's; `-c`, `-e`, `-m` (alone or grouped, `-uc`) run text or a module, not a file.
  - `useradd`, `usermod` and `chsh` take a login shell as data (`-s /bin/bash`): with the names taken as data.
  - Survey of Omarchy v4.0.4 (c668141), all 63 `omarchy-install-*` and `omarchy-remove-*` recipes, the old scan against the
    new: no new problem, none gone; two new notes, both Omarchy's own Quickshell folder (`qs ipc -p "$OMARCHY_PATH/shell"`
    in `bin/omarchy-shell`, `systemd-cat … quickshell -p "$OMARCHY_PATH/shell"` in `bin/omarchy-launch-shell`), in the
    browser setup's closure. Its 183 files are not pinned; they are the running desktop's own shell, which the session
    runs anyway: a note for the person who pins, not a refusal (the integrator decides).
  - Tests: `tests/run-in-container.sh --network host`: `Ran 59 tests … OK`, exit 0 (Recipes.test_what_pr_10s_merge_left
    new: each case of the note, an interpreter's script, a shell function that runs its arguments, the cases read as
    before, the folder note); 10 mutants of the change each fail it. `validate: ok`; the six recipes of the catalog pass
    the scan against the Omarchy 4.0.4 checkout and the 43 pins match.
  - Merged as 22f4101 (opus PASS); two LOW limits recorded by the integrator: a command-string runner (`script -qc`,
    `su -c`, `tmux new`) handed `bash $OMARCHY_PATH/x` of a missing, suffix-less file; an unknown runner handed a
    suffix-less path outside Omarchy, data by design.
- 2026-10-28, Grassfield Store step 3b2, the AUR (this repository's half; branch `claude/pensive-thompson-fhk5um`
  fast-forwarded to main 22f4101; grassfield's half is its 3b2 PR, ADR-0037 SD21–SD23):
  - The AUR's two commands, Omarchy's `omarchy-pkg-aur-add` and `omarchy-pkg-drop` (`AUR_COMMANDS`), are pinned and
    scanned always, whether or not the catalog lists an AUR app: an AUR search result in the Store takes the same path,
    and the Store refuses an AUR operation unless both are pinned and match (SD21). `pin_files`, `pin` and `check-env`
    take them with the setups' recipes (`pinned_recipes`); `check-env` reports a finding as `AUR command <name>: …`.
    The lock is unchanged: both, and `omarchy-pkg-missing`, were already pinned through the setups.
  - `validate`: a catalog with an `aur` app needs the "omarchy" object and both commands pinned, with the
    `omarchy-pkg-missing` that `omarchy-pkg-aur-add` calls first (`AUR_PINS`; the integrator's note on grassfield #36: the
    Store requires the same, `requiredPins`).
  - `check-env` on an `aur` app: refused when a repository of Omarchy's stable mirror has the name (yay would install the
    repository's; the Store refuses it too) or when the AUR does not know it; `catalog-facts.sh` asks the AUR's web
    service (RPC v5 info) only when the catalog lists an AUR app, and keeps the name and version of each answer that
    reads as a package (`aur-packages.txt`; new command `catalog.py aur-packages`). The catalog lists none today.
  - catalog/README.md: the AUR source and the pins of its two commands; `omarchy.lock`'s comment.
  - Tests: `tests/run-in-container.sh --network host`: `Ran 59 tests … OK`, exit 0 (Rules.test_omarchy,
    Recipes.test_pins, Recipes.test_pin_command, Recipes.test_check_env and Sources.test_sources_pass_and_icons_resolve
    extended); 9 mutants of the change (each check removed, the commands left out of the pins or of either scan) each
    fail them. `validate: ok`;
    `pin` on Omarchy v4.0.4 in a copy of `catalog/`: `nothing changed`, exit 0, the same pins. The facts' AUR step, run
    alone against the AUR with `yay-bin visual-studio-code-bin gs-surely-not-on-the-aur`: exit 0, the two known names
    with their versions, the unknown one absent.
- 2026-10-30, Grassfield Store step 3c part 3, "Get Flatpak…" (this repository's half; branch
  `claude/pensive-thompson-fhk5um` restarted from main b2005ca; grassfield's half is its 3c part 3 PR, ADR-0037 SD24):
  - Get Flatpak's command, Omarchy's `omarchy-pkg-add` (`FLATPAK_COMMAND`), is pinned and scanned always, as the AUR's two
    commands are: the Store installs the `flatpak` package only through `omarchy-pkg-add flatpak` in Omarchy's terminal,
    and only while the catalog pins it and the installed files match. `pinned_recipes` takes it; `check-env` reports a
    finding as `Get Flatpak command omarchy-pkg-add: …`, and refuses when Omarchy's stable mirror has no `flatpak`
    package (`FLATPAK_PACKAGE`). The lock's pins are unchanged (`omarchy-pkg-add` and `omarchy-pkg-missing` were pinned
    through the setups); its comment names the command.
  - `validate`: an "omarchy" object always pins `bin/omarchy-pkg-add` and the `omarchy-pkg-missing` it calls first
    (`FLATPAK_PINS`, the Store's `requiredPins`); without the object, the Store does not offer Get Flatpak….
  - catalog/README.md: Get Flatpak's command among the pins.
  - Tests: `tests/run-in-container.sh --network host`: `Ran 59 tests … OK`, exit 0 (Rules.test_omarchy, Recipes.test_pins
    and Recipes.test_check_env extended); 4 mutants of the change (the command left out of the pins, the validation, the
    scan, the package check) each fail them. `validate: ok`. `check-env` with Omarchy v4.0.4 and the stable mirror's
    package list: nothing about Get Flatpak (`flatpak` 1:1.18.4-2 in [extra]); the same 10 findings as main from this
    session's partial copy of the application-entry facts, unrelated.

- 2026-10-31, the build container on Omarchy's own repository too (branch `claude/build-omarchy-repo` from main 33cd831;
  the owner asked for it while the integrator is away, « Fait les 4 »):
  - Found while Software Update step 3 was reviewed: `build/pacman.conf` left `[omarchy]` out, so grassfield-desktop's
    BUILD-DEPS recorded `[extra]`'s quickshell (0.3.2-1). Omarchy users run `[omarchy]`'s (0.3.2.r7.g2b4501a-1, checked
    on pkgs.omarchy.org on 2026-10-31). The client's compatibility check compares quickshell's whole version (grassfield
    ADR-0033 s3.4), so a published channel would have refused every update that changes a tracked package. Local builds
    on the owner's machine were not affected.
  - `build/pacman.conf`: `[omarchy]` (`https://pkgs.omarchy.org/stable/$arch`) first, as Omarchy 4.0.6's
    `pacman-stable.conf`. Among what Grassfield builds against, it has only quickshell; none of the 137 packages of
    `archlinux:base` is in it.
  - `scripts/build-channel.sh`:
    - trusts `[omarchy]`'s packaging key as an Omarchy machine does: by the fingerprint Omarchy pins
      (`omarchy-update-keyring`, 40DFB630FF42BCFFB047046CF0134EE680CAC571), fetched over HTTPS from keys.openpgp.org and
      used only if the file holds that one key (`pacman-key --add`, `--lsign-key`);
    - after makepkg, checks that each version grassfield-desktop's BUILD-DEPS records is the one pacman installs from
      `build/pacman.conf` (`pacman -Sddp`), and prints it with its repository.
  - `tests/e2e.sh`: two expectations: the key line, and BUILD-DEPS's five lines with quickshell from `[omarchy]`.
  - README: the build package set.
  - Tests:
    - `tests/e2e.sh --grassfield <grassfield at b6fdedf>` on the fix: exit 0, 423 PASS, 0 FAIL. The real PKGBUILD was
      built four times on the new package set; build-channel.sh's BUILD-DEPS check passed each time, since it would have
      stopped the build otherwise.
    - Second run with the two new expectations (2370faa, grassfield at db67a5f's parent b369f16): exit 0, 425 PASS, 0
      FAIL. The build printed the line naming Omarchy's signer by its pinned fingerprint (now worded `[omarchy] signer
      trusted, fingerprint …`, see the gitleaks note below) and BUILD-DEPS
      `qt6-base 6.12.0-3` [extra], `quickshell 0.3.2.r7.g2b4501a-1` [omarchy], `hyprland 0.56.2-4` [extra],
      `aquamarine 0.15.1-1` [extra], `kcoreaddons 6.31.0-1` [extra].
    - gitleaks on the branch: three `generic-api-key` findings, all Omarchy's public signer fingerprint next to the word
      "key" (scripts/build-channel.sh, tests/e2e.sh, this file). They are not secrets: the fingerprint is public, pinned in
      Omarchy's own `omarchy-update-keyring`. Already pushed, so they are listed in a new `.gitleaksignore` (history is
      never rewritten), and the files now say "fpr"/"signer"; gitleaks then: no leaks.
  - The integrator's review of 4ea067a (opus, security and supply-chain): FAIL on one gap; provenance, the key check and the
    gitleaks entries hold. Answered in the next commit:
    - MAJOR: tests/smoke.sh (CI's test job) never trusted [omarchy]'s signer, so quickshell from [omarchy] would have been
      refused. One helper, scripts/omarchy-trust.sh, now does the pinned-fingerprint step for build-channel.sh and
      smoke.sh alike; smoke.sh also checks that quickshell came from [omarchy].
    - Minor: [omarchy] first also wins a virtual dependency it provides. qt6-webengine's ttf-font would have been
      [omarchy]'s 152 MB maplemono-nf-cn: the build installs ttf-dejavu from [extra] first. Mesa answers opengl-driver
      because every depends array names it first. The build prints which packages came from [omarchy], and the e2e
      expects quickshell alone.
    - Minor: the lsign trusts Omarchy's signer for [core] and [extra] too, since pacman has one keyring for every
      repository: a SigLevel can be set per repository, but there is no per-repository keyring. That is the same as an Omarchy machine, in a container thrown away after
      one build or test. It is said in the helper.
    - Nits: a secret key in the answer is refused too (only one primary key, public); `pacman -Sddp` reads /dev/null, not
      the loop's input; the helper removes its temporary folder on every path.
    - Information, from grassfield ADR-0033 s3.4: builds from this set record quickshell 0.3.2.r7.g2b4501a-1 and qt6-base
      6.12.0-3. A machine still ordered like Omarchy 4.0.4, with [omarchy] last (quickshell 0.3.1-1, qt6-base 6.11.2-3),
      has those updates refused by Software Update until Omarchy 4.0.6's migration 1791403252 puts [omarchy] first and
      its next update aligns it. This is expected. The owner's local builds are not affected.
  - The integrator's delta re-review of aec4294: PASS; before the merge, the e2e on aec4294. Run here with grassfield
    main 0f5ad09: exit 0, its summary "47 checks, 0 failure(s)" (426 PASS lines with check-tree's own, 0 FAIL). Among them
    "[omarchy]'s signer trusted by Omarchy's pinned fingerprint", "only quickshell came from [omarchy]" and the BUILD-DEPS
    expectation. The earlier "423" and "425" were the same kind of PASS-line count. CI's two jobs, replayed in containers
    on aec4294: the build rc 0 (check-tree all PASS), and smoke.sh 7 checks, 0 failures, quickshell
    0.3.2.r7.g2b4501a-1 from [omarchy].
  - Next: the integrator's merge.

- 2026-11-04/05 (integrator): first publication and build speed.
  - Live at packages.grassfield.site, unannounced (owner decision of 2026-11-04). Beta snapshots:
    - 20261104T230435Z-1982baefa907: 1.0.0rc2-1;
    - 20261104T234957Z-cd39bd000509: 1.0.0rc3-1 and grassfield-keyring 20261104-1.
    Database and packages verified with gpgv against the owner's key (E4921A382C349308BAA50D2F44C31B5D862EBEFA): Good
    signature. Immutable package headers. stable answers 404 (no release; the stable job skips: "nothing to publish").
  - #17 (fbacfe07): publish.py makes the snapshot folder 0755 (mkdtemp's 0700 broke the upload), test `LocalStoreModes`.
  - #18 (96be0c93, opus security PASS):
    - timings in every build summary;
    - ccache and pacman caches for branch builds only; no cache of any kind in a run that can reach the release job
      (`USE_CACHE`, guarded by tests/test_workflows.py, which fails in CI without PyYAML);
    - zstd -T0 -3 written down;
    - the tag poll every 10 minutes behind `GRASSFIELD_TAG_POLL`, set to `on` 2026-11-05 01:02Z.
    Measured branch builds of v1.0.0-rc3: 24 min 48 s cold (41936088220), 17 min 45 s warm (41939837100). Release
    builds stay about 25-27 min by design.
  - #19 (25102076, opus security PASS):
    - the artifact holds regular files only (upload-artifact follows links);
    - a release-capable build takes only a tag whose commit is HEAD and on grassfield's main;
    - stronger guard tests with mutations.
    Dev run 41946828738: build and test success with the new upload folder. The ancestry step has not run in CI yet (branch
    runs skip it): check its log on the first tag build of main.
  - The poll: a manual run (41948705401) succeeded and started nothing (rc2 and rc3 built and listed). GitHub's scheduler
    throttles this repository: with the old `*/15` cron, scheduled runs came every 4-8 hours, and none came in the 45
    minutes after the variable was set. The integrator starts the build right after tagging; the poll is the fallback.
    An immediate start needs a token secret in grassfield and a tag workflow there (owner step, optional).
- 2026-11-09, branch `feat/bundled-apps` (owner decision: Sanaga is the default browser, Notes the built-in Notes app; grassfield
  ADR-0055 is the other half): `grassfield-sanaga/` and `grassfield-notes/`, one PKGBUILD each, pinned to
  a9e0e561bfc8105efa5d9d56844c1c18034d04fd (sanaga 0.4.0, 79 commits) and 2daf1c887a93e7a0931626194546bb88b0aeffe8
  (grassfield-notes 1.0.0, 24 commits); nothing published, no secret, no tag. ADR-0033 b.6 is unchanged: the browser's package
  is `grassfield-sanaga` with `provides=(sanaga)` and `conflicts=(sanaga)` (a self-built `sanaga` is removed once, README).
  - Source: GitHub's archive of the full commit with its SHA-256 (makepkg checks no checksum of a git source); `cargo fetch
    --locked`, offline `--frozen` build, `check()` runs `cargo test`; pkgver `<Cargo version>.r<count>.g<sha7>`.
  - `scripts/bump-app.sh` (one-step bump, `--verify` for the reviewer), `scripts/app-check.sh` (reuse rule: `.BUILDINFO`
    records the PKGBUILD's SHA-256); `build-channel.sh` builds both before the desktop, signs, reuses, ships them in every
    release build; `tests/smoke.sh` installs them through grassfield-desktop's depends; `tests/test_apps.py` and a publisher
    test. No Rust cache added (docs/build-caches.md says why). `check-tree.sh`, `sign-release.sh`'s names unchanged.
  - Review of PR #22 (FAIL) fixed: each app is built by `scripts/build-app.sh` in its own container (root installs the
    dependencies, then makepkg without -s as an unprivileged user with no sudoers entry, a fresh HOME, a scrubbed
    environment; only the package leaves); `build-channel.sh --apps DIR` takes it through `app-ingest.sh` and `app-check.sh`
    (allowed paths only, no .INSTALL or hook, dependency lines, PKGBUILD hash) and installs it with `--noscriptlet`;
    `pin-check.sh` reads every source and checksum array (architecture-suffixed ones too) and refuses install= and
    replaces=; `sign-release.sh prepare` runs `app-check.sh` on the release's apps (a published package cannot hide a
    changed PKGBUILD); CI runs `bump-app.sh --verify` (catalog.yml and in each app container); smoke.sh checks
    `pacman -Qq sanaga` names grassfield-sanaga; each package ships THIRD-PARTY-LICENSES.txt and the font licence texts.
  - Re-review of PR #22 (FAIL on the package gate) fixed: `app-check.sh` reads the members with `scripts/pkg-members.py`
    (Python tarfile on the zstd stream: refuses any pax header such as security.capability, ACLs and flags, non-root owners,
    setuid, setgid, sticky, group- or world-writable modes, and every type but file and folder; a stream scan where python3 is
    absent), requires exactly the app's own paths (one binary, its .desktop, icons, metainfo, licences; no usr/share/doc),
    one line per single-valued .PKGINFO key; `release-apps-check.sh` (sign-release prepare) selects apps by .PKGINFO name and
    refuses a release whose desktop depends on an app it lacks; smoke.sh looks for the desktop's depends on
    grassfield-sanaga and grassfield-notes; README lists the libalpm hooks that can match and why they are accepted.
  - Third review of PR #22 (FAIL: the parsers): the signed artifact is now canonical. `scripts/app-repack.sh` (a third
    container, no network) extracts each app package with bsdtar and --no-xattrs --no-acls --no-fflags, checks the tree on the
    filesystem (file types, root owner, modes, empty getfattr, allowed paths, no repeated path or .PKGINFO), rebuilds it as
    makepkg does (modes, owner, mtimes = builddate, regenerated .MTREE, zstd -T1: byte-reproducible) and proves it by
    extracting the result with xattrs enabled; only that file goes to the signer and the desktop's container. The Python
    reader and the grep fallback are removed (the repack makes them unnecessary); app-check.sh is the second check.
    Tests run it under fakeroot (CI: as root in the container) on crafted packages: a bad-mtime header with a hidden xattr
    (the control shows libarchive applies it), an 8 MiB package with an xattr, two .PKGINFO, a duplicate path, a symlink, a
    `..` path, setuid, world-writable, a foreign owner, .INSTALL. CI's check job on 2c70286 did not start ("workflow file
    issue", 0 jobs): the workflow files are unchanged since the run that passed, no YAML error was found; every workflow
    file is now checked (duplicate keys, job and step shape) by tests/test_workflows.py.
  - Fourth review of PR #22 (the canonical repack is sound, five fixes): bsdtar's `-p` placed after `--no-xattrs --no-acls
    --no-fflags` switched them back on (CI's catalog run failed 2 Repack tests as root): `-p` now comes first; the repack
    parses the untrusted file only unprivileged (setpriv: uid 65534, no capabilities, no_new_privs) after a zstd and ustar magic
    check, creates the archive with --uid 0 --gid 0 --uname root --gname root (no chown), prints the libarchive version and
    documents that the pinned image must be refreshed for its security fixes (no job does it: the integrator); path segments
    are only [A-Za-z0-9._@+-] (a newline name would read back as another database entry); .PKGINFO and .BUILDINFO are
    generated from our PKGBUILD (`makepkg --printsrcinfo`), the originals only compared (an ESC licence line is refused);
    the Repack tests that need real xattrs and owners run only as root in a container (CI, or docker through
    tests/run-in-container.sh) and are reported "NOT VERIFIED" otherwise; fakeroot runs the listing-based ones.
  - Fifth review of PR #22 (PASS, two follow-ups): the repack's step 0 now decompresses with zstd alone to a plain file and
    requires a real tar (size multiple of 512 under a cap, valid checksum on the first header, ustar at offset 257, GNU tar
    listing the same members), so no cpio, zip, 7-Zip or compressed archive inside the zstd frame reaches libarchive; and
    scripts/app-reverify.sh (called by build-channel.sh before signing, in the desktop's container) repacks the repacked file again
    and refuses any difference, so the signed file does not rest on the repack container alone.
    Open: the app containers keep the network (one container cannot cut it for cargo alone); the legal review of the
    licences is the owner's; a release rebuilds both apps in CI each time.
- 2026-12-26, grassfield's usage audit (A6-05, A6-06, A10-03), branch `claude/adoring-goldberg-mzvdoy` and its PR:
  - `catalog/apps/`: the 20 apps that had none get their name and one sentence of ours, English and French; sources, ids and
    categories unchanged. No icon: Arch's app data has one for these 20 (`archlinux-appstream-data` 20261017-1), and the rule gives
    ours only to an app without metadata. Those 20 show the generic glyph until the Store has read that data (21.6 MB, fetched
    from pacman's mirror after our catalog and checked).
  - `catalog.yml` also runs every Monday: the same job, no secret; `publish.yml` is untouched.
  - `grassfield-sanaga` pkgrel 2: also installs `assets/FONTS-LICENSE.md`, with or without it in the source (grassfield
    ADR-0055 D-3).
  - Tests, in a throwaway Arch chroot: `Ran 217 tests … OK (skipped=1)`, exit 0 (the skip needs docker); the three new tests
    fail on `main`'s files; `catalog.py validate`: ok; both channels built, signed with a throwaway key and verified: ok; `pin-check.sh`
    and `bump-app.sh --verify` on both apps: exit 0; the recipe's new line run on the pinned source installs the notice.
    grassfield's own reader (`apps/store/src/catalog.cpp`, `storemodel.cpp`) reads the built file: 23 apps, none dropped.
  - Before the PR, on 46ff6c5, CI's `check` job replayed step by step in its own image: every step exit 0 (`Ran 217 tests …
    OK (skipped=2)`, both pins `ok`, 16319 packages, 51 entries and 1604 AppStream components gathered, `check-env: ok`, both channels
    verified). `tests/release-build.sh`: 36 checks, 0 failures. gitleaks: no leaks.
  - Not run: the package builds (a build of grassfield-sanaga was started and stopped before its end: the pin moves again soon),
    `tests/e2e.sh`, the workflow itself.
- 2026-12-26, branch `claude/jolly-turing-8fvl0w`: Omarchy builds its own Hyprland (0.57.2-12.1) and aquamarine in `[omarchy]`, before
  Arch's 0.57.2-2 in `[extra]`; a machine and our build container install the first.
  - `tools/watch_toolkit.py` read `[extra]`'s: it now takes each package from the first repository that has it. A change made only in
    Omarchy's Hyprland would have called for no rebuild.
  - `tests/e2e.sh` expected quickshell alone from `[omarchy]`: Hyprland and aquamarine may come from there too. Not run since.
  - Tests: `python3 -I -m unittest discover -s tests -p "test_watch*.py"` in a throwaway Arch container: `Ran 36 tests … OK`, exit 0. The watch on
    the real repositories, read only: exit 0, "nothing to do: the published Grassfield matches Omarchy's stable and rc" (both serve
    0.57.2-12.1, the one 1.0.0rc14-1 was built with).
- 2026-12-27, branch `claude/jolly-turing-8fvl0w`: the two bundled apps for Grassfield 1.0.0-rc16, from their `main`:
  - `grassfield-sanaga` 0.7.0.r249.gb0c90f0-1 (was 0.6.0.r204.g67b0296-2) and `grassfield-notes` 1.1.0.r106.geeb95be-1 (was
    1.0.0.r40.g0fcc1fd-1). `bump-app.sh --verify` on both: exit 0, "is the pin it says".
  - Independent review (ADR-0055 D-5): Sanaga read from 67b0296 to b0c90f0 and Notes from 0fcc1fd to eeb95be, pin to pin, each by a reader
    that wrote none of it; what they found was repaired before these pins, and both were accepted. Both vendor zbus 5 with the
    repair of RUSTSEC-2026-0724 brought back from 6.9.0 (`vendor/zbus/BACKPORT.md` in each): to be dropped when accesskit takes zbus 6.9.
  - Tests, in the throwaway Arch container of `tests/run-in-container.sh`: `Ran 218 tests … OK (skipped=2)`, exit 0.
  - Built with `build-app.sh`, then `app-repack.sh` and `app-check.sh`, in containers:
    exit 0 for both, their own tests run by `check()`; `app-check.sh` on the repacked files: exit 0 for both.
  - A whole beta channel built from grassfield 165648bc3 (the common branch of its request 237) with these two apps, in a container, signed
    with a throwaway key: `build-channel.sh` exit 0, `check-tree.sh`: 0 failure(s). The wallpapers' photographs came from the published
    package (Wikimedia refuses this address). Its packages installed with `pacman -U` on an Omarchy 4.6.3 virtual machine: exit 0.
  - CI's three first runs on this branch stopped in `catalog-facts.sh`: its container is synced with Arch's mirrors first, and pacman kept
    those newer databases instead of Omarchy's stable ones, so the facts were Arch's of the day; since Arch's appstream-data of 27 December they
    named a package the stable mirror does not have (404). The script now drops them first. Reproduced in a container (Arch's mirrors, then the
    script: exit 1), repaired: exit 0, 15787 packages, 47 entries without `[omarchy]`, 1604 components. The release builds were never
    concerned: their containers start without databases.
  - The same script asked the AUR about an empty name when the catalog lists no AUR app: no longer. A failed download names its address.
  - Nothing published, no tag, no run started. The tag poll is on: a new grassfield tag starts a build by itself, whose publication
    asks the owner's approval.
- 2026-12-27, PR #28 merged; then the same branch, restarted from `main`: `grassfield-sanaga` 0.7.0.r251.g599ef37-1 (was
  r249.gb0c90f0-1), Sanaga's icon redrawn so that Qt's Dock draws it whole. `bump-app.sh` then `--verify`: exit 0. Independent review
  (ADR-0055 D-5) of b0c90f0..599ef37: accepted, three files changed (the icon, its generator, the changelog), no dependency.
  `Ran 218 tests … OK (skipped=2)`, exit 0; `build-app.sh`, `app-repack.sh`, `app-check.sh`: exit 0, the icon in the package is the source's.
- 2026-12-27, PR #29 merged; then the same branch with PR #30 (the notices of the crates) merged into it, and the pins that go with rc16:
  `grassfield-sanaga` 0.7.0.r255.g891885e-1 (was r251.g599ef37-1) and `grassfield-notes` 1.1.0.r120.g816ec4b-1 (was r106.geeb95be-1).
  `bump-app.sh` then `--verify` on both: exit 0.
  - Independent review (ADR-0055 D-5), pin to pin, by a reader that wrote none of it: Sanaga 599ef37..891885e (the notices of its libraries, no
    source file changed) and Notes eeb95be..816ec4b (egui 0.38.1, chrono, tracing, async-io, the notices): both accepted, no repair asked.
    The 432 crates of Notes' lock file compared with their checksums: no difference; the vendored zbus is still the one in use.
  - `Ran 218 tests … OK (skipped=2)`, exit 0. `build-app.sh`, `app-repack.sh`, `app-check.sh` on both: exit 0, which is the full `makepkg` that PR #30
    could not run; `THIRD-PARTY-NOTICES.txt` is in both packages, the vendored zbus included.
  - README and `docs/first-run.md` say that the tag poll is on, as it is since 2026-11-05.
- 2026-12-30, branch `cast-pkg-local`: `grassfield-cast-helper` 0.5.0-1, the program Wireless Display runs for a Google Cast television (grassfield
  ADR-0118; README.md, "The optional program"). Somebody else's (Conava/cast-helper, MIT, Go), pinned to the commit of its release v0.5.0
  (f1a50cd). It goes the way of the two apps (pin, container of its own, repack, checks, signature); the desktop does not depend on
  it and its build never installs it. The evidence below is of the first version (61c4cf6), before its security review: the next entry corrects it.
  - `scripts/app-lib.sh` now says where each package's source comes from and whether it has a `.desktop` file; `pin-check.sh` and `bump-app.sh` read it there.
  - Evidence, in throwaway containers of the pinned image: `build-app.sh`: exit 0 (its `bump-app.sh --verify` "is the pin it says", the archive's checksum "Passed",
    "all modules verified", 1 min 19 s); `app-repack.sh` with no network, `app-check.sh`, `app-reverify.sh`: exit 0. In the package: `usr/bin/cast-helper` (0755) and six licence files.
  - That very package, changed: an extra unit, a setuid binary, an install script, one more `provides`: refused by `app-check.sh`, `app-repack.sh` and
    `app-reverify.sh`. Another checksum in the PKGBUILD: `--verify` exit 1, and makepkg alone "did not pass the validity check". One byte of the binary changed: only
    `app-reverify.sh` refuses it (as for the apps, no check proves what a build container made).
  - `sign-release.sh`, `check-tree.sh --trusted` and `tools/publish.py` with a small fake desktop, a throwaway key: exit 0. On that channel
    grassfield's own `shell/services/wireless-parts.sh` answers `cast-helper offered`; `pacman -Spdd … cast-helper` gives `grassfield-cast-helper`; Omarchy v4.6.3's
    `omarchy-pkg-add cast-helper` installs it, exit 0; the program answers protocol 9, version 0.5.0. Without the package: "target not found".
  - The lines of `build-channel.sh` that take the packages, cut from the script and run on it: signed, shipped, not installed; reused from the tree the second time.
  - `tests/run-in-container.sh`: `Ran 234 tests … OK (skipped=2)`, exit 0. `tests/release-build.sh`: 36 checks, 0 failures.
  - Not run: a whole `build-channel.sh` of a grassfield tag, the whole `tests/smoke.sh` (its new lines were, on the channel above), `tests/e2e.sh`, the workflows, a television.
  - Nothing published. After the merge the next grassfield tag or rebuild takes it to beta, with no approval.
- 2026-12-30, same branch: the corrections of its security review. It had found no way to the key, the desktop's build, the other packages or the snapshot.
  - **It no longer holds a release back.** `build.yml` builds the packages of `optional_apps` (now in `scripts/app-lib.sh`) in a step of their own: one that fails is
    left out, with a warning and a line in the run's summary. The release job then keeps the channel's current one (`published-optional.sh`, `sign-release.sh prepare`), because the
    database of a release without it would take it from everyone. Its signature must be by a key `keyring/` trusts, then `app-check.sh --published`. The two apps stop the build, as before.
  - **Taking it out** is one edit, its name out of `optional_apps`. "A release without it passes" was false in the first version: `tests/smoke.sh` and three unit tests required it. They now follow the tree.
  - `bump-app.sh --verify` compares the checksum before anything reads the archive. The names asked are `grassfield-cast-helper` everywhere (`provides` and `conflicts` stay). README: picture and
    sound, what `install-missing` runs, the search over HTTP, youtube.com. One point differs from the review: that search does run while Grassfield shows a list of televisions (it is part of `discover`).
  - **Go**: 0.5.0-1 is built with Go 1.27.4, the one of Omarchy's stable mirror on 2026-12-30. 1.27.5 (2026-12-08) has, says the review, security fixes in encoding/json and net/http: `pkgrel`
    goes up once the mirror has it. The daily toolkit watch now opens an issue of its own when the published binary and the mirror have two Go versions.
  - Evidence, in throwaway containers of the pinned image:
    - `build.yml`'s step, cut from the file and run with `bash -e`: the real package built and repacked, exit 0 (194 s), checksum of the archive 57c07ead…; with no network: `::warning title=grassfield-cast-helper
      is not in this build`, the summary's section, nothing in `apps/all`, exit 0 (10 s).
    - `tests/smoke.sh`'s lines, cut from the file, with that package on a small signed channel, a repository with its own `cast-helper` placed before it: 4 PASS, "says its version (0.5.0)"; on a channel
      without it: "NOTE: this build has no grassfield-cast-helper", no FAIL. The Go read by `watch_toolkit.py` in that package: 1.27.4.
    - `tests/release-build.sh`: "43 checks, 0 failure(s)", exit 0. New: a release without the package keeps the published 0.4.0-2, same file and signature, through `sign`, `check-tree.sh --trusted` and `publish.py`;
      unsigned, signed by an untrusted key, another signed package under its name, a setuid binary: refused; its name out of the list: published without it.
    - `tests/run-in-container.sh`: `Ran 248 tests … OK (skipped=3)`, exit 0. The way out, on two copies: the list emptied, `Ran 248 tests … OK (skipped=3)`, exit 0; the folder deleted too, `OK (skipped=16)`, exit 0.
  - Not run: a whole `build-channel.sh` of a grassfield tag, the whole `tests/smoke.sh`, `tests/e2e.sh`, the workflows on GitHub, the real bucket (a fake `aws` instead), a television. Skipped here: the test
    of the watch's issues in that container (no `jq`; run on the host, OK).
  - Known limit: if another release publishes a newer one between a release's preparation and its publication, `publish.py` refuses the older database (never back). A stored release build is never
    replaced: it takes a rebuild with a higher pkgrel, or a newer tag. The catalog waits meanwhile, as that refusal comes before it in the same run.
- 2026-12-30, same branch: the second security reading ("fit to merge") and its five corrections.
  - A bump already published is never reverted: when the build's own package is older than the channel's, `sign-release.sh prepare` takes it out with a warning and keeps the channel's, signature checked, as
    for a missing one. Before, `publish.py` would have refused the whole release, and the catalog with it.
  - The daily watch: whatever is wrong with the published `grassfield-cast-helper` (not served, another checksum, unreadable) is a note, and a rebuild of the desktop that is due still starts. Its issue, now titled
    "Toolkit watch: grassfield-cast-helper needs a look", is opened too when the published version is not the PKGBUILD's, or when the channel lacks the package although its `grassfield-desktop` names it in its optdepends.
    So it also opens after each bump, until the channel's next release: the issue says so.
  - Evidence, in throwaway containers of the pinned image: `tests/run-in-container.sh`: `Ran 252 tests … OK (skipped=3)`, exit 0 (the watch's issues need `jq`: run on the host, OK);
    on a copy with the list emptied and the folder deleted: `Ran 252 tests … OK (skipped=16)`, exit 0. `tests/release-build.sh`:
    "45 checks, 0 failure(s)", exit 0; new: the build's own 0.3.0-1 beside a published 0.4.0-2 (warning, 0.4.0-2 still offered after `publish.py`), and a newer one, which stays.
  - Not run: the watch against the real channel, the workflows on GitHub, and what the entry above lists.

## Tests run
- O22 follow-up (`docs/evidence/o22-2026-10-27/`, on f678b7d / db904b8, grassfield 448a381 and 4b7aa31): unit tests 53
  OK; release-build.sh 36/0; install-repro (main deletes one of two keys, this branch both); guard.sh 6/0 (4b7aa31
  refused after makepkg, 448a381 built, the dependency in both sets); smoke.sh 6/0 (the keyring installed as a
  dependency); e2e.sh 44/0; gitleaks clean. On the merge of main 4a49c07 (003c0f5): unit tests 55 OK, release-build.sh
  36/0.
- PR #6's follow-up: `tests/run-in-container.sh --network host`: `Ran 55 tests … OK`, exit 0. The CI check job replayed in
  a throwaway container: docker exit 0 (`validate: ok`; 15832 packages, 51 entries, 1604 AppStream components; `check-env:
  ok`; both channels verified; no temporary GnuPG home left). `pin` on v4.0.4 in a copy of `catalog/`: `nothing changed`,
  exit 0, the lock byte for byte the same, 19 notes.
- Store step 2: `tests/run-in-container.sh --network host`: `Ran 54 tests … OK`, exit 0. The CI check job replayed in a
  throwaway container: docker exit 0 (`validate: ok`; 15831 packages, 51 entries and 1604 AppStream components gathered;
  `check-env: ok`; both channels built, signed with a throwaway key and verified; no temporary GnuPG home left).
- Software Update step 1b: see its entry above (unit tests, release-build, the end-to-end, the CI path with keyring/ as
  after O11, GitHub's `check` job).
- Store step 1 follow-up: `tests/run-in-container.sh --network host`: `Ran 46 tests … OK`, exit 0, nothing skipped (47 with
  the parity commit, in the CI replay). The CI check job replayed in a throwaway container: docker exit 0 (`validate: ok`,
  `check-env: ok`, both channels built, signed with a throwaway key and verified).
- Store step 1 review fixes: `tests/run-in-container.sh --network host` (throwaway archlinux:base container): `Ran 40 tests
  … OK`, exit 0, nothing skipped (the signature and publisher tests make throwaway ed25519 keys there). Outside a
  container: `Ran 40 tests … OK (skipped=21)`. `python3 -I tools/catalog.py validate`: ok.
- Store step 1: `tests/run-in-container.sh` (throwaway archlinux:base container): 28 tests OK (the signature tests make
  throwaway ed25519 keys there). The CI check job replayed step by step in a throwaway container: docker exit 0 (validate
  ok, 15792 packages, 41 entries and 1604 AppStream components gathered, check-env ok, both channels built, signed,
  verified).
- Store step 0: none (docs only).
- 2026-11-09, bundled apps: `python3 -I -m unittest discover -s tests` outside a container: `Ran 152 tests ... OK (skipped=31)`
  (test_apps.py: 21 tests run; the container-only publisher tests, including the apps' one, run in CI's check job);
  `bash -n` of the scripts; `scripts/bump-app.sh --verify` on both pins: exit 0 (versions, counts and checksums from the
  network); a bump of a scratch copy from an older pin to the pin rewrote the PKGBUILD byte for byte; Notes at the pin:
  `cargo test --frozen --release --jobs 4`: 43 passed, exit 0, headless; `--write-icon` and the ImageMagick resize: exit 0;
  Sanaga at the pin: `cargo check --frozen --tests` with the SYSTEM_DEPS stubs: exit 0 (no webkitgtk-6.0 here: its tests
  are CI's). No container ran (docker not usable by the agent).

## Open
- Pruning of old snapshots (7 days, `tools/publish.py`) and of packages no snapshot names.
- The guard test's known limits (code review is the control): an obfuscated GITHUB_ENV write, a docker `--cache-from`,
  `rsync --copy-links`, a self-ancestry check.
- The tag poll's real latency depends on GitHub's scheduler (hours here); see the 2026-11-04/05 entry.

- 2026-12-27, branch `claude/trusting-cori-dk36ju` (the legal position before the public 1.0, grassfield ADR-0109): the packages of Sanaga and Notes
  carry the notices their crates ask for. `_licenses()` in both PKGBUILDs writes `THIRD-PARTY-NOTICES.txt` beside the list of crates; `license=()` names
  the licences of what is built in; pkgrel 2.
  - Evidence: `_licenses` run on each app's `main` with the crates of its `Cargo.lock`: 239 texts for Sanaga, 186 for Notes; the crates published
    without a licence file are named with their project. `python3 -m unittest tests.test_apps`: the test that starts an Arch container could not
    reach a mirror in that session, the others pass.
  - A full `makepkg` of both was run on 2026-12-27 with the next pins (above): exit 0.

- 2026-12-27, the rules written for **beta without an approval, stable with one** (owner decision): CLAUDE.md, README, first-run,
  build-caches and the comments of the workflows. No job changed: the reviewers are a setting of each environment ("Owner steps").
  What follows from it: a merge to `main`, a new tag (the poll) and the toolkit watch's rebuild reach beta with nobody asked; a
  plain `vX.Y.Z` tag reaches beta before stable is approved; both environments hold the same signing key, so what protects it on
  beta is who can write to `main`. Contract: grassfield ADR-0033 (amended on 2026-12-27).

- 2026-12-28, the build of a suffixed tag has no `release` job for stable. With stable's approval kept and beta's removed, the
  run of `v1.0.0-rc16` waited for an approval of `publish-stable` that writes nothing, and `publish.yml`, which starts only
  when the whole run has succeeded, waited with it. A plain `vX.Y.Z` tag still has both jobs: its publication on beta waits for
  the owner's answer about stable, and does not start if the answer is no (the entry above says otherwise: open question
  below). Its beta build is signed and stored by then, so the next push to `main` publishes it on beta all the same. `publish.yml` still asks for `publish-stable` after each run; beta does not wait for that one.
  `tests/test_workflows.py` pins the channels, the environments and the conditions of both jobs.

## Open questions (owner)
- **`grassfield-cast-helper` on a shared network** (2026-12-30): the picture and all the computer's sound, calls included, go to the television. README.md and
  grassfield's specification advise a network the person trusts. The owner has the details of the security reading, and decides whether that is enough for the 1.0.
- **Beta of a plain tag** (2026-12-28). The decision of 2026-12-27 lets beta publish without an approval, but for a `vX.Y.Z` tag it waits
  for stable's (above). Either publish beta as soon as its own `release` job is done, or keep the wait and say so in grassfield
  ADR-0033. Recommended: keep it; a plain tag is rare, and the owner is there for stable. A "no" to stable does not hold beta
  back for long: the next push to `main` publishes the stored build, unless it is withdrawn (`scripts/rollback.sh`).
- **The date of an unchanged catalog** (2026-12-26; grassfield's usage audit, A6-06). The Store calls a catalog older than 30 days
  old, in its settings, and the publisher leaves an unchanged one alone, so its date moves only when we change something. Either:
  1. as today: the date says when the catalog last changed, and the weekly check says it still holds;
  2. the publisher publishes an unchanged catalog again once the published one is two weeks old, and `publish.yml` also starts
     twice a month: ADR-0037 g.2 is amended first in grassfield, and each start asks the approval of stable.
     Recommended: a date that moves also tells a Store that it is not being served an old copy.
- Settled (2026-12-27, the owner): the Store supports the Omarchy versions Grassfield supports, and nothing leaves the catalog. It is done in
  grassfield, not here: the Store carries the list of what Omarchy's recipes run for each release it was read against, 4.6.0 to 4.6.3
  (`omarchy-setups.json`, grassfield ADR-0080), so Firefox, Steam, Heroic, the AUR and "Get Flatpak…" work there with
  `catalog/omarchy.lock` still at v4.0.4. A later Omarchy release needs its files read again there.
- **Icons of the three apps without metadata** (Heroic Games Launcher, Spotify, Visual Studio Code): the Store shows its
  generic glyph for them until they are installed. A publisher's icon is allowed (ST10) with its licence and origin, marked "needs
  legal review", and needs that review before it is published. None is added.
- Settled before. The owner's decisions of 2026-10-27 (legal review with the integrator, recorded on grassfield PR
  #25 and in grassfield ADR-0037 e.10; the full list in grassfield's legal dossier) settle the two questions that were
  here:
  - the section names stay as they are (Discover, Create, Work, Play, Develop): a risk the owner accepts;
  - the category names stay the neutral ones;
  - publishers' icons, screenshots and AppStream texts are shown as provided, with their source;
  - the app name "Grassfield Store" and "Get" / "Open" stay, with the macOS command labels.
  The owner closed the legal review on 2026-12-27 (grassfield ADR-0109); publishing and announcing stay the owner's.

## Owner steps
- Done (2026-12-27): beta without an approval, stable with one. The beta `release` job of
  `v1.0.0-rc16` (run 52203428795) started 4 seconds after it was made, with no approval on the run; stable's waits for the owner.
- Done (2026-11-04): the deploy key, the protected `publish-stable` and `publish-beta` environments (required reviewer,
  main only) with the signing key and storage secrets, the Worker and its routes. The integrator may tag, approve the
  publish runs and deploy the Worker after the reviews pass (owner delegation of 2026-11-04); announcing stays the owner's.
- Optional: a token secret in grassfield for an immediate build on a tag.
- Done (2026-12-28): `v1.0.0-rc16` is on beta, with Sanaga 0.7.0 and Notes 1.1.0 (build run 52203428795, publish run 52233771052).

## Next
- `grassfield-cast-helper`: the merge, **before grassfield's 1.0.0-rc21 is built**: that candidate asks pacman for `grassfield-cast-helper` (ADR-0118), which the channel would not have. Then `pkgrel` 2 once Omarchy's stable mirror has Go 1.27.5; Settings > Displays tried on a machine of the beta channel with a television.
- The integrator's review of step 3c part 3's half (this branch's PR, Get Flatpak's command pinned), with grassfield's
  3c part 3 PR.
- Store step 4 (the Updates page), one PR in grassfield, with this repository's half when the catalog's contract changes
  (ADR-0037 g).
- The Store's later steps add to the catalog (icons for apps without metadata after the legal review).
