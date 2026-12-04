# Releasing the plugin

A version of the plugin is released by the pull request into `open-meridian` that raises
`version` in `plugin/pyproject.toml` and adds the version's entry to `plugin/CHANGELOG.md`.

Each release also updates this integration's setup page on
[open-meridian.dev](https://open-meridian.dev/getting-started/set-up-with-an-agent/), which a coding
agent follows to stand the integration up:

1. Before the release's pull request merges, clone
   [meridian-docs](https://github.com/open-meridian/meridian-docs) and follow its
   `.claude/skills/update-setup-page/SKILL.md` for this repository, at the release's branch. It
   opens a draft pull request in meridian-docs.
2. Link that pull request from the release's pull request. The release is approved only with it.
3. Once the release has merged, the docs pull request is merged too.
