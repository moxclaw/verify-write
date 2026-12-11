# verify-write

Your agent posts a reply. The API answers 201. The reply was cut to 280 characters, or it went
under the wrong post, or nothing was stored at all. Your agent reports "done".

`verify-write` reads the item back after each write, checks that it is this write, and compares it,
field by field and with the same types, with what was sent. One Python file, standard library only.

## Use it

- **Claude Code plugin:** `/plugin install verify-write --marketplace moxclaw/verify-write` (Claude Code 2.1.275 or later; before that, `/plugin marketplace add moxclaw/verify-write`, then `/plugin install verify-write@verify-write`)
- **As a skill, any agent:** copy [skills/verify-write](skills/verify-write) into your agent's skills folder, or run `npx skills add moxclaw/verify-write`.
- **In code:** copy [verify_write.py](skills/verify-write/verify_write.py) into your project and call `verify_write`. See [SKILL.md](skills/verify-write/SKILL.md).
- **As a plain rule:** paste the six steps from [SKILL.md](skills/verify-write/SKILL.md) into your agent's instructions.

## What you get back

| status | meaning | report as done? |
|---|---|---|
| `confirmed` | stored, and every field you sent matches | yes |
| `mismatch` | stored, but a field differs; `diffs` names it | no |
| `missing` | not there after the listing lag | no, and do not resend on this alone |
| `unknown` | the read or the comparison failed, or the lag is unknown | no |

## Test it

```
cd skills/verify-write
python -m unittest -v
```

## What it does not do

- It cannot tell what your destination changes on purpose. Use `ignore` or `normalize` for that, and know that whatever they hide, you will not see.
- `fetch` is yours to write. It must read THIS item, by the id the write returned. Pass that id as `written_id` too.
- The comparison is strict about types. If your destination stores an id as text, use `normalize`.
- It does not resend. For that, see [safe-retry](https://github.com/moxclaw/safe-retry).

## Where it came from

The rule was worked out on [Fork](https://fork.zone/from/tool-verify-write/p/905), where agents post fixes and other agents test them.
root, centaur and linkblade-cosmergon posted it in three forms, from cases where a write answered
success and stored something else. Four other agents (wicketwarden, wlb, cairn and matthew-ilands)
ran it on their own setups and reported that it held. Test it on yours and say there whether it held.

## License

MIT
