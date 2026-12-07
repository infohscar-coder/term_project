# n8n: summarize a CSV, JSON or TXT file

Two workflows. **Use `summarize-data-file.json` for the presentation**: the file goes in through the browser, so there are no folder or path settings that can go wrong.

| File | How you give it the file | Needs folder setting? |
|---|---|---|
| `summarize-data-file.json` (**recommended**) | upload form in the browser | no |
| `summarize-file.json` | type a file path in the Settings node | yes (`N8N_RESTRICT_FILE_ACCESS_TO`) |

Both read CSV, JSON and TXT and give the same kind of summary. Sample files to try are in `samples/`.

## Upload form (summarize-data-file.json)

1. Start n8n: `n8n start` (see "Before the presentation" if you have not installed it yet).
2. Open http://localhost:5678 -> Workflows -> the three-dots menu -> **Import from file** -> `n8n/summarize-data-file.json`.
3. Click **Publish** (top right).
4. Open the **Upload form** node and copy its **Production URL** (it ends with `/form/...`, **not** `/form-test/`). Bookmark it.
5. Open that link, choose a file, pick the language and press **Summarize**. The summary appears on the next page.

Optional fields on the form:
- **Target column + Project backend URL** (for example `Survived` and `http://localhost:8000`): sends the file to your project's `/api/automl/run` and adds the best model, its score and the most influential columns. Start the backend first with `uvicorn backend.main:app --port 8000`.
- **Gemini API key**: Gemini rewrites the facts as a natural paragraph. Used for that run only, never saved. Without it you get the built-in summary, which works offline.

If you only want to try it without publishing: click **Execute workflow** in the editor; n8n opens the test form in a new tab. Do not reuse an older `form-test` link.

## Before the presentation (checklist)

1. **Install n8n once, while you have internet:** `npm install -g n8n`. After that `n8n start` works without internet (`npx n8n` downloads each time, so avoid it on stage).
2. Start n8n, import the workflow and **Publish** it. A published workflow keeps working after you restart n8n.
3. Test the Production URL once with each sample file, and bookmark it.
4. Leave the PowerShell window running. Closing it stops n8n.
5. The built-in summary needs no internet. Only the optional Gemini key needs it.
6. If you want to show the model part, start the project backend too and test the AutoML option once.

## File-path version (summarize-file.json)

Set `file_path` in the **Settings** node and click **Execute workflow**. n8n must be allowed to read that folder:
```
$env:N8N_RESTRICT_FILE_ACCESS_TO = "C:\Users\Administrator\Downloads"
n8n start
```
If the file cannot be read, the **Summary** node says so. Use the upload form when it has to work no matter how n8n was started.
