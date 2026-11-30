# ADR-605: Every package runs a pinned md2ui release; none holds md2ui code

**Status:** active
**Domain:** CLI tools and shells
**Read when:** you build or change a host package (the Claude Desktop extension, the Claude Code
plugins, the OpenAI plugin for ChatGPT Desktop and Codex), package md2ui for another host,
publish a new md2ui release, or wonder why a fresh install previews in the wrong fonts. The
packages, their launcher and their tests live in their own repository,
[github.com/md2ui/plugins](https://github.com/md2ui/plugins); setup steps are in its README.

## Decision

**Each host package runs the published md2ui, pinned to one release, with
`uvx --from md2ui==<version> <console script>`.** A package holds host metadata, thin skills
that point at `guide`, and at most a launcher. It never holds a copy of md2ui's code or notes.
It runs md2ui's console scripts (`md2ui-mcp`, `md2ui-mcp-window`, and the working-line hook
`md2ui-activity`), never a module path, so a module can move without breaking a package.
The theme is the package's one setting, wherever the host supports settings; left empty, the
server uses a `THEME.md` in the folder it starts in, else the default shipped in the package
(`session.default_theme_path`).

**The pin is exact, and every package names the same one.** A new md2ui release is a change to
the packages: the pin moves in all of them at once, with their version. md2ui-plugins' tests
run against the release they name and fail while any package names another.

**The Claude Desktop extension has a launcher; the others do not.**
- **Desktop** starts an extension with its own `python3`, and a GUI app does not inherit the
  shell's `PATH`. So the extension's launcher finds `uvx`, drops a theme setting that arrived
  unset, and then replaces itself with the same command a person would run.
- **Hosts started from a shell** (Claude Code, Codex, ChatGPT Desktop's plugin) run `uvx`
  over stdio directly. An installed plugin cannot reach outside its own folder, so a launcher
  would have to be copied into each.

**A font comes only from the lock, and only with a person's consent or `--fetch`.** A server
started with `--fetch` fetches a locked font it lacks on first use, verified against the
package's `assets/fonts.lock`, into the per-user cache. A font a custom theme names that md2ui
does not lock is a setup step: a package may ship it as a user-invoked skill, never one the
model invokes by itself.

**Packages are published as source, and their builds nowhere.** The Claude Code and Codex
marketplaces are the repository itself (`.claude-plugin/marketplace.json` and
`.agents/plugins/marketplace.json` at its root). A built bundle (`.mcpb`) is a build output and
is never committed.

## Why

- **One copy of the code: the release on PyPI.** A package that names a release runs exactly
  the code that was published and tested, on any machine with uv, and a bundle with its own
  copy would drift from it. uv keeps one cached environment per release, so the server and the
  hook share it and start without a download after the first.
- **An exact pin, not a range.** md2ui is pre-1.0 and anything may change between releases; a
  package's tool list and its skills are written against one server, so a range would let a
  host start a server its package does not describe.
- **A launcher is the only way to fail clearly where the host gives no shell.** Run directly, a
  missing `uvx` shows up as a server that never starts. The launcher says so, on stderr, where
  the host logs it.
- **A font fetch stays visible and bounded.** Only a locked file, from its pinned source and with
  its checksum, is ever fetched, and only where fetching is on.
- **The skills stay thin** so the notes exist once, in `skills/`, served by `guide`.

## Constraint created

- **The launcher stays standard-library-only and Python-3.9-safe**, and never writes to stdout
  outside `--dry-run`.
- **A package's tool list is its server's.** md2ui-plugins' packaging tests compare them, so a
  tool added to a server here is listed in its packages too, in the next release they pin.
- **A console script a package runs is public surface.** Renaming or removing one breaks every
  package that pins a release after the change.
- **A package passes `--fetch` only for a local install** (ADR-602). A hosted server never
  does.

## Reconsider when

- **A host can install a Python package itself** (an MCPB `uv` server type that Claude Desktop
  supports, or the like): the Desktop launcher can give way.
- **md2ui reaches 1.0** and keeps compatibility within a major version: an exact pin can become a
  range.
- **A package runs on Windows or Linux.** The Desktop extension declares `darwin` only, because
  the window has only been run there.
