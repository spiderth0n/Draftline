# Example NDA template

**Example text only. This is not legal advice.** The clauses here are generic sample wording to show how
Draftline handles legal drafts: automatic clause numbering, `{{variables}}`, `{{clause:id}}`
cross-references, and redlines. Do not sign or rely on it. Have a qualified lawyer prepare or review any
real agreement.

- `contract.yaml`: manifest, disclaimer and variables
- `clauses/`: one Markdown file per clause
- `revisions/v1/`: an earlier revision, used to demo `draftline diff`

Try it from the repo root:

```bash
draftline build -p examples/nda-template -o dist/nda
draftline diff -p examples/nda-template examples/nda-template/revisions/v1 WORKTREE -o dist/nda-redline.html
```
