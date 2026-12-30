# RAG Access Control

## Answer a real question

Copy [`.env.example`](.env.example) to `.env` if you don't have one yet. Set `GEMINI_API_KEY` for `AI_MODEL=gemini/gemini-3.5-flash-lite`. To test the connection with fictional data, run `python3 -m rag_access_control.demo --live` in this checkout.

Use Python 3.12+ with an [existing SQLite index](HOW_IT_WORKS.md#use-your-own-documents). Pass the signed-in tenant and user from your trusted application. Provide a JSON object with `question` and `vector` on standard input. Compute that vector with the same encoder used to index the documents.

```sh
python3 -m rag_access_control --index documents.sqlite --encoder my-encoder-v1 \
  --tenant oak --user sam --limit 3 --allow-hosted < local/query.json
```

For example, a two-dimensional index accepts `{"question":"When does the library close?","vector":[1,0]}`. The command opens the index read-only. Only the question and winning passages go to the model. The host checks that the quotation occurs in the selected passage and repeats the search before releasing the answer. A revocation can suppress the answer after submission, but it cannot recall data already sent. No match or an unsupported question yields `{"answer":null}`.

Python hosts can call `rag_access_control.answer(index, principal, question, vector, k=3, allow_hosted=True)`. The returned `Answer` has `text`, `document_id` and `position`. Verify relevance separately. An exact quotation can still answer the wrong question.

**Model settings.** Keep the key in the ignored `.env` or the shell. Installed packages use the shell. Use `ollama/MODEL_TAG`, `openai/MODEL_ID` or `custom/MODEL_ID` with the matching settings for other providers. Legacy `DEMO_MODEL` settings still work. Omit `--allow-hosted` for a trusted loopback server. Use only a local server that does not forward data. Hosted requests may incur charges.

## Try the fictional example

Sam asks when Atlas launches. The project plan says **14 October**. The update for staff says **autumn**. When Sam leaves the launch team and asks again, which passage should the assistant see?

This Python library checks document permissions before it ranks passages for retrieval-augmented generation (RAG). Your application supplies the signed-in user and the question's embedding. One SQLite statement selects readable documents, ranks their vectors and returns text only for the winning passages.

**[Run the demo](#run-it-yourself)** · [Try a local model](#try-a-local-model) · [Technical walkthrough](HOW_IT_WORKS.md) · [Check the evidence](HOW_IT_WORKS.md#check-the-evidence) · [Permission query](rag_access_control/_sql.py)

## What happens to the date?

The [demo](rag_access_control/demo.py) asks for one passage each time. If the search picked the closest match first and threw it away when Sam lost access, Sam could get nothing. Checking permissions first leaves room for the staff update.

| Who asks | What comes back | Why |
| --- | --- | --- |
| Sam at Oak | 14 October | Sam belongs to the launch team. |
| Jo at Oak | Autumn | The plan names Jo as a reader, but the vendor restriction takes priority. |
| Ari at Oak | No context | Ari has no matching grant. |
| Sam at Elm | 3 March | Elm has its own plan under the same document ID. |
| Sam at Oak again | Autumn | Sam left the launch team and kept staff access. |

The first and last searches use the same question, vectors and documents. Only Sam's group membership changes. All the people and documents are fictional.

## Run it yourself

Use Python 3.12 or newer. The first demo counts words and runs offline with the Python standard library.

```sh
git clone https://github.com/vais-hnav/rag-access-control.git
cd rag-access-control
python3 -m rag_access_control.demo
```

If you downloaded the ZIP, open a terminal in the unpacked folder containing `pyproject.toml` and run the last command.

Compare the first and last entries for Sam at Oak.

```text
Sam at Oak | Launch team member
  launch-plan [0]  cosine 0.802
  The launch date for Atlas is 14 October.

Sam at Oak | Launch access revoked, still on staff
  staff-update [0]  cosine 0.390
  Atlas will launch in the autumn. We will share an exact date later.
```

Those lines show the actual passages your application could send to a language model. The offline demo stops there.

## Ask a model for the answer

```sh
python3 -m rag_access_control.demo --live
```

Each successful search sends the fictional question and one permitted passage in a fresh request. The demo checks that the answer occurs in that passage. Expect four requests, with no request for Ari. Sam's answer at Oak should change from **14 October** to **autumn**. Retrieval and embeddings stay local.

## Try a local model

Repeat the five searches with [BGE small English v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5). From the repository root on macOS or Linux, run these commands.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ".[semantic]"
python -m rag_access_control.demo --semantic
```

The first run downloads the model unless it's already cached. It runs on the CPU without an API key. Look for `384 dimensions` at the top. In our run the scores changed, but all five searches returned the [same results](HOW_IT_WORKS.md#compare-the-two-runs).

## Try changing one thing

Jo has a direct grant and a group restriction on the same document. [Remove just the restriction](HOW_IT_WORKS.md#change-one-membership) in a temporary index and repeat the search. Jo can now see the date. This is why a membership update needs to include groups that restrict access, too.

To use your own documents, start with the [Python example](HOW_IT_WORKS.md#use-your-own-documents). Your application authenticates users, supplies embeddings and decides what to do with the returned passages.

## Check the results

```sh
python3 -m unittest discover -v
```

Asking for one passage used to bring **100 readable passages** into Python in our [test case](tests/test_boundaries.py). The caller saw just one, so testing the final answer missed the extra work. Now the scorer still compares all 100 permitted vectors, but SQLite returns one passage. The 30 forbidden matches never reach the scorer.

The [walkthrough](HOW_IT_WORKS.md#check-the-evidence) shows how to count the returned text, change a permission while a search is running and check that deliberately broken queries fail.

## How the project came together

The [original plan](PLAN.md) explains why Sam asks twice. The [implementation log](IMPLEMENTATION.md) links each phase to its commit and test results.
