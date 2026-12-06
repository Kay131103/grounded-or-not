"""FastAPI wrapper that serves the grounded checker as a web page.

Run locally:  uvicorn webapp.app:app --reload
On Hugging Face Spaces (Docker SDK) this is started by the Dockerfile.
"""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from grounded import check_answer

app = FastAPI(title="Grounded or not", version="1.0.0")

EXAMPLE_REFERENCE = """Customers may return unused items within 30 days of delivery.
A receipt or order number is required.
Refunds go to the original payment method within 5-7 business days after inspection.
Customers pay return shipping unless the item arrived damaged.
Clearance items cannot be returned."""

EXAMPLE_ANSWER = """A receipt or order number is required.
Refunds arrive within 24 hours.
Clearance items can be returned.
Customers always pay return shipping."""

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Grounded or not</title>
<style>
  :root { color-scheme: light dark; }
  * { box-sizing: border-box; }
  body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; margin: 0;
         background: #f6f7f9; color: #1c2430; }
  header { background: #16213a; color: #fff; padding: 1.2rem 1.5rem; }
  header h1 { margin: 0 0 .3rem; font-size: 1.35rem; }
  header p { margin: 0; opacity: .75; font-size: .9rem; }
  main { max-width: 900px; margin: 0 auto; padding: 1.2rem 1.5rem 3rem; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
  @media (max-width: 700px) { .grid { grid-template-columns: 1fr; } }
  label { display: block; font-weight: 600; margin: .9rem 0 .35rem; }
  textarea { width: 100%; min-height: 9.5rem; padding: .7rem; border: 1px solid #c6ccd4;
             border-radius: 8px; font: inherit; resize: vertical; background: #fff; }
  textarea:focus { outline: 2px solid #2f5fd0; border-color: #2f5fd0; }
  .row { display: flex; gap: .6rem; margin-top: 1rem; flex-wrap: wrap; }
  button { font: inherit; padding: .55rem 1.2rem; border-radius: 8px; border: 1px solid transparent;
           cursor: pointer; }
  #check { background: #2f5fd0; color: #fff; }
  #check:disabled { opacity: .6; cursor: wait; }
  #example { background: #fff; border-color: #c6ccd4; }
  .summary { display: flex; gap: .5rem; flex-wrap: wrap; margin: 1.1rem 0; }
  .chip { padding: .3rem .75rem; border-radius: 999px; font-size: .85rem; font-weight: 600; }
  .supported     { background: #d8f3dd; color: #1c6b2f; }
  .contradicted  { background: #fde2e1; color: #a4262c; }
  .not_supported { background: #fdf1d6; color: #8a5a00; }
  .uncertain     { background: #e4e7ee; color: #4a5568; }
  .claim { background: #fff; border: 1px solid #dfe3ea; border-radius: 10px;
           padding: .85rem 1rem; margin-bottom: .7rem; }
  .claim .verdict { font-weight: 700; font-size: .8rem; text-transform: uppercase;
                    letter-spacing: .04em; }
  .claim blockquote { margin: .55rem 0 0; padding: .45rem .8rem; border-left: 3px solid #c6ccd4;
                      background: #f6f7f9; border-radius: 0 6px 6px 0; font-size: .92rem; }
  .claim blockquote small { color: #6a7383; }
  .error { background: #fde2e1; color: #a4262c; padding: .7rem 1rem; border-radius: 8px; }
  .hidden { display: none; }
  footer { text-align: center; font-size: .85rem; color: #6a7383; margin-top: 2rem; }
</style>
</head>
<body>
<header>
  <h1>Grounded or not</h1>
  <p>Check whether each claim in an answer is supported by a reference document.</p>
</header>
<main>
  <div class="grid">
    <div>
      <label for="reference">Reference document</label>
      <textarea id="reference" spellcheck="false"></textarea>
    </div>
    <div>
      <label for="answer">Answer to check</label>
      <textarea id="answer" spellcheck="false"></textarea>
    </div>
  </div>
  <div class="row">
    <button id="check">Check grounding</button>
    <button id="example" type="button">Load example</button>
  </div>
  <section id="output" class="hidden"></section>
  <footer>A conservative rule-based prototype &mdash; verdicts are heuristics, not proof.
    <a href="https://github.com/Kay131103/grounded-or-not">Source code</a></footer>
</main>
<script>
const ref = document.getElementById('reference');
const ans = document.getElementById('answer');
const out = document.getElementById('output');
const checkBtn = document.getElementById('check');
const exampleBtn = document.getElementById('example');

exampleBtn.addEventListener('click', () => {
  ref.value = %EXAMPLE_REFERENCE%;
  ans.value = %EXAMPLE_ANSWER%;
});

checkBtn.addEventListener('click', async () => {
  out.classList.remove('hidden');
  checkBtn.disabled = true;
  checkBtn.textContent = 'Checking…';
  try {
    const res = await fetch('/api/check', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({reference: ref.value, answer: ans.value})
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Request failed');
    render(data);
  } catch (err) {
    out.innerHTML = '<div class="error">' + escapeHtml(String(err.message || err)) + '</div>';
  } finally {
    checkBtn.disabled = false;
    checkBtn.textContent = 'Check grounding';
  }
});

function render(data) {
  const chips = Object.entries(data.summary)
    .map(([status, count]) => '<span class="chip ' + status + '">' + status + ': ' + count + '</span>')
    .join('');
  const cards = data.claims.map(c => {
    const evidence = (c.evidence || [])
      .map(e => '<blockquote>' + escapeHtml(e.text) +
                ' <small>(statement ' + e.statement + ')</small></blockquote>')
      .join('');
    return '<div class="claim">' +
           '<span class="verdict chip ' + c.verdict + '">' + c.verdict + '</span>' +
           '<p><strong>' + escapeHtml(c.claim) + '</strong></p>' +
           '<p>' + escapeHtml(c.reason) + '</p>' + evidence + '</div>';
  }).join('');
  out.innerHTML = '<div class="summary">' + chips + '</div>' + (cards || '<p>No claims found.</p>');
}

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, ch =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
}
</script>
</body>
</html>"""


class CheckRequest(BaseModel):
    reference: str
    answer: str


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (PAGE
            .replace("%EXAMPLE_REFERENCE%", repr(EXAMPLE_REFERENCE))
            .replace("%EXAMPLE_ANSWER%", repr(EXAMPLE_ANSWER)))


@app.post("/api/check")
def check(request: CheckRequest) -> JSONResponse:
    try:
        claims = check_answer(request.reference, request.answer)
    except (ValueError, RuntimeError) as error:
        return JSONResponse(status_code=400, content={"detail": str(error)})
    counts = {status: sum(c["verdict"] == status for c in claims)
              for status in ("supported", "contradicted", "not_supported", "uncertain")}
    return JSONResponse({"summary": counts, "claims": claims})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 7860)))
