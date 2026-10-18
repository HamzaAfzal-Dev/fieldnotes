# M3 public-corpus independent review packet

Status: **awaiting independent review**. Generated from the frozen fixture files; this is not a completed review.

Corpus identity: `94e50f39a16edc30001429bfd037d3f9e23ebb1a911f7803d087f41745d1eebd`. Cases identity: `547e955d6914b458423d61fe591e38362d0f72f4f9d522331c2739f3f7abec5a`.

The current hybrid diagnostic meets the proposed Recall@10 target (0.860), while MRR@20 fell from 0.601 to 0.591. Q16/Q40 lost prior coverage; Q23/Q24/Q36 recovered. Do not change labels solely to improve retrieval scores.

Reviewer: _pending_. Review date: _pending_. Intended-user coverage assessment: _pending_. Decision on the recall/ranking tradeoff: _pending_.

For each case, check whether the question is answerable, whether every gold passage supports it, and whether another passage is equally valid. Record corrections, ambiguity, exclusions and reasons independently of the ranking. Negative cases require an explicit unsupported judgment against the complete permitted scope. Scope/offset/hash validation alone is not semantic review.

Author follow-up flags (not independent judgments): Q18's short gold quote names CPU-bound work without the full I/O contrast; Q32/Q43 use a short fragment that needs surrounding lifespan context. Q48/Q49 are negative only within their explicit source filters, so review the permitted scope rather than the entire workspace. Preserve current labels until adjudication.

Use the [corpus/source mapping](corpus.json) to resolve filter IDs and the [public evaluation guide](README.md) for provenance, licenses and the v3/v4 tradeoff. The linked canonical files and their reproduced licenses remain the evidence source of truth. This packet includes source excerpts for review; it contains only licensed public fixtures.

## Q01 — paraphrase (tuning)

Question: Can I return the response before some follow-up work finishes?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `background-tasks:span-1` — [FastAPI 0.115.0 background tasks](../../evals/public/sources/background-tasks.txt), canonical characters 93–274.

> This is useful for operations that need to happen after a request, but that the client doesn't really have to be waiting for the operation to complete before receiving the response.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q02 — paraphrase (holdout)

Question: Must a background task function be asynchronous?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `background-tasks:span-2` — [FastAPI 0.115.0 background tasks](../../evals/public/sources/background-tasks.txt), canonical characters 1236–1336.

> It can be an `async def` or normal `def` function, **FastAPI** will know how to handle it correctly.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q03 — paraphrase (tuning)

Question: What happens to background tasks added at different dependency levels?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `background-tasks:span-3` — [FastAPI 0.115.0 background tasks](../../evals/public/sources/background-tasks.txt), canonical characters 2497–2582.

> all the background tasks are merged together and are run in the background afterwards

Reviewer judgment / alternative evidence / notes: _pending_.

## Q04 — paraphrase (holdout)

Question: Why consider a separate task queue for work spread across servers?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `background-tasks:span-4` — [FastAPI 0.115.0 background tasks](../../evals/public/sources/background-tasks.txt), canonical characters 5114–5212.

> they allow you to run background tasks in multiple processes, and especially, in multiple servers.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q05 — paraphrase (tuning)

Question: What determines whether two browser addresses share an origin?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `cors:span-1` — [FastAPI 0.115.0 cors](../../evals/public/sources/cors.txt), canonical characters 377–529.

> An origin is the combination of protocol (`http`, `https`), domain (`myapp.com`, `localhost`, `localhost.tiangolo.com`), and port (`80`, `443`, `8080`).

Reviewer judgment / alternative evidence / notes: _pending_.

## Q06 — paraphrase (holdout)

Question: Why is allowing every origin insufficient for authenticated browser requests?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `cors:span-2` — [FastAPI 0.115.0 cors](../../evals/public/sources/cors.txt), canonical characters 1684–1803.

> excluding everything that involves credentials: Cookies, Authorization headers like those used with Bearer Tokens, etc.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q07 — identifier (tuning)

Question: Which request headers identify a CORS preflight?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `cors:span-3` — [FastAPI 0.115.0 cors](../../evals/public/sources/cors.txt), canonical characters 4242–4332.

> These are any `OPTIONS` request with `Origin` and `Access-Control-Request-Method` headers.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q08 — paraphrase (holdout)

Question: Does the CORS middleware permit cross-domain traffic by default?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `cors:span-4` — [FastAPI 0.115.0 cors](../../evals/public/sources/cors.txt), canonical characters 2475–2568.

> The default parameters used by the `CORSMiddleware` implementation are restrictive by default

Reviewer judgment / alternative evidence / notes: _pending_.

## Q09 — identifier (tuning)

Question: Should I invoke a dependency when passing it to Depends?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `dependencies:span-1` — [FastAPI 0.115.0 dependencies](../../evals/public/sources/dependencies.txt), canonical characters 4995–5113.

> You **don't call it** directly (don't add the parenthesis at the end), you just pass it as a parameter to `Depends()`.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q10 — paraphrase (holdout)

Question: What recurring application concerns can dependency injection handle?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `dependencies:span-2` — [FastAPI 0.115.0 dependencies](../../evals/public/sources/dependencies.txt), canonical characters 769–917.

> * Have shared logic (the same code logic again and again).
> * Share database connections.
> * Enforce security, authentication, role requirements, etc.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q11 — paraphrase (tuning)

Question: How do I ensure dependency cleanup runs even when a request fails?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `yield-dependencies:span-1` — [FastAPI 0.115.0 yield dependencies](../../evals/public/sources/yield-dependencies.txt), canonical characters 2209–2316.

> you can use `finally` to make sure the exit steps are executed, no matter if there was an exception or not.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q12 — paraphrase (holdout)

Question: Why can swallowing an exception in a yield dependency hide the failure?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `yield-dependencies:span-2` — [FastAPI 0.115.0 yield dependencies](../../evals/public/sources/yield-dependencies.txt), canonical characters 5987–6041.

> FastAPI won't be able to notice there was an exception

Reviewer judgment / alternative evidence / notes: _pending_.

## Q13 — paraphrase (tuning)

Question: Where should a background task create the resources it owns?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `yield-dependencies:span-3` — [FastAPI 0.115.0 yield dependencies](../../evals/public/sources/yield-dependencies.txt), canonical characters 11695–11781.

> you should create the resources for background tasks inside the background task itself

Reviewer judgment / alternative evidence / notes: _pending_.

## Q14 — paraphrase (holdout)

Question: What should I do with an exception caught inside a yield dependency?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `yield-dependencies:span-4` — [FastAPI 0.115.0 yield dependencies](../../evals/public/sources/yield-dependencies.txt), canonical characters 6955–6998.

> you should re-raise the original exception.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q15 — paraphrase (tuning)

Question: Where does FastAPI run a route declared with normal def?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `async:span-1` — [FastAPI 0.115.0 async](../../evals/public/sources/async.txt), canonical characters 21504–21560.

> it is run in an external threadpool that is then awaited

Reviewer judgment / alternative evidence / notes: _pending_.

## Q16 — paraphrase (holdout)

Question: Does calling a synchronous helper automatically move it to a worker thread?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `async:span-2` — [FastAPI 0.115.0 async](../../evals/public/sources/async.txt), canonical characters 23287–23371.

> If your utility function is a normal function with `def`, it will be called directly

Reviewer judgment / alternative evidence / notes: _pending_.

## Q17 — paraphrase (tuning)

Question: How are synchronous dependency functions executed?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `async:span-3` — [FastAPI 0.115.0 async](../../evals/public/sources/async.txt), canonical characters 22352–22557.

> The same applies for &#91;dependencies&#93;(tutorial/dependencies/index.md){.internal-link target=_blank}. If a dependency is a standard `def` function instead of `async def`, it is run in the external threadpool.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q18 — paraphrase (holdout)

Question: What distinguishes CPU-bound work from time spent waiting for I/O?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `async:span-4` — [FastAPI 0.115.0 async](../../evals/public/sources/async.txt), canonical characters 13805–13928.

> the work in a computer is done by a <abbr title="Central Processing Unit">CPU</abbr>, they call these problems "CPU bound".

Reviewer judgment / alternative evidence / notes: _pending_.

## Q19 — identifier (tuning)

Question: Do TestClient tests need to be declared as async functions?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `testing:span-1` — [FastAPI 0.115.0 testing](../../evals/public/sources/testing.txt), canonical characters 1322–1390.

> Notice that the testing functions are normal `def`, not `async def`.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q20 — exact (holdout)

Question: Which dependency must be installed before using TestClient?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `testing:span-2` — [FastAPI 0.115.0 testing](../../evals/public/sources/testing.txt), canonical characters 530–654.

> To use `TestClient`, first install <a href="https://www.python-httpx.org" class="external-link" target="_blank">`httpx`</a>.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q21 — identifier (tuning)

Question: How should pytest test functions be named?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `testing:span-3` — [FastAPI 0.115.0 testing](../../evals/public/sources/testing.txt), canonical characters 941–994.

> Create functions with a name that starts with `test_`

Reviewer judgment / alternative evidence / notes: _pending_.

## Q22 — paraphrase (holdout)

Question: How do I construct the client for testing my FastAPI application?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `testing:span-4` — [FastAPI 0.115.0 testing](../../evals/public/sources/testing.txt), canonical characters 871–939.

> Create a `TestClient` by passing your **FastAPI** application to it.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q23 — paraphrase (tuning)

Question: How can return typing prevent extra fields from leaking in responses?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `response-model:span-1` — [FastAPI 0.115.0 response model](../../evals/public/sources/response-model.txt), canonical characters 1311–1394.

> It will **limit and filter** the output data to what is defined in the return type.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q24 — paraphrase (holdout)

Question: What happens when a route returns data missing a required output field?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `response-model:span-2` — [FastAPI 0.115.0 response model](../../evals/public/sources/response-model.txt), canonical characters 916–982.

> it will return a server error instead of returning incorrect data.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q25 — identifier (tuning)

Question: Which decorator option filters private fields from the output?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `response-model:span-3` — [FastAPI 0.115.0 response model](../../evals/public/sources/response-model.txt), canonical characters 18407–18551.

> Use the *path operation decorator's* parameter `response_model` to define response models and especially to ensure private data is filtered out.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q26 — identifier (holdout)

Question: Which exception belongs in a WebSocket endpoint instead of HTTPException?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `websockets:span-1` — [FastAPI 0.115.0 websockets](../../evals/public/sources/websockets.txt), canonical characters 3894–3926.

> we raise a `WebSocketException`.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q27 — identifier (tuning)

Question: How can a server detect that a WebSocket client disconnected?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `websockets:span-2` — [FastAPI 0.115.0 websockets](../../evals/public/sources/websockets.txt), canonical characters 4903–4984.

> the `await websocket.receive_text()` will raise a `WebSocketDisconnect` exception

Reviewer judgment / alternative evidence / notes: _pending_.

## Q28 — paraphrase (holdout)

Question: Why does the sample chat connection manager fail across multiple processes?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `websockets:span-3` — [FastAPI 0.115.0 websockets](../../evals/public/sources/websockets.txt), canonical characters 5710–5853.

> as everything is handled in memory, in a single list, it will only work while the process is running, and will only work with a single process.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q29 — paraphrase (tuning)

Question: Where can I intercept both incoming requests and outgoing responses?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `middleware:span-1` — [FastAPI 0.115.0 middleware](../../evals/public/sources/middleware.txt), canonical characters 67–240.

> A "middleware" is a function that works with every **request** before it is processed by any specific *path operation*. And also with every **response** before returning it.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q30 — paraphrase (holdout)

Question: Do background tasks execute before or after request middleware?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `middleware:span-2` — [FastAPI 0.115.0 middleware](../../evals/public/sources/middleware.txt), canonical characters 849–890.

> they will run *after* all the middleware.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q31 — identifier (tuning)

Question: How can browser code read a custom response header?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `middleware:span-3` — [FastAPI 0.115.0 middleware](../../evals/public/sources/middleware.txt), canonical characters 1878–1914.

> using the parameter `expose_headers`

Reviewer judgment / alternative evidence / notes: _pending_.

## Q32 — paraphrase (holdout)

Question: Where could I initialize a model shared by application requests?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `lifespan:span-1` — [FastAPI 0.115.0 lifespan](../../evals/public/sources/lifespan.txt), canonical characters 894–934.

> loading a shared machine learning model.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q33 — paraphrase (tuning)

Question: When does the code before yield in the lifespan function execute?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `lifespan:span-2` — [FastAPI 0.115.0 lifespan](../../evals/public/sources/lifespan.txt), canonical characters 3218–3321.

> The first part of the function, before the `yield`, will be executed **before** the application starts.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q34 — paraphrase (holdout)

Question: Can I combine lifespan handling with startup and shutdown event callbacks?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `lifespan:span-3` — [FastAPI 0.115.0 lifespan](../../evals/public/sources/lifespan.txt), canonical characters 4802–4906.

> If you provide a `lifespan` parameter, `startup` and `shutdown` event handlers will no longer be called.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q35 — paraphrase (tuning)

Question: Is vector retrieval exact or approximate before an index is added?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `pgvector:span-1` — [pgvector 0.8.0 README](../../evals/public/sources/pgvector.txt), canonical characters 5183–5274.

> By default, pgvector performs exact nearest neighbor search, which provides perfect recall.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q36 — paraphrase (holdout)

Question: Why can filtered approximate vector search return fewer matches than expected?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `pgvector:span-2` — [pgvector 0.8.0 README](../../evals/public/sources/pgvector.txt), canonical characters 12340–12416.

> With approximate indexes, filtering is applied *after* the index is scanned.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q37 — paraphrase (tuning)

Question: Why can an HNSW index be created before inserting any vectors?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `pgvector:span-3` — [pgvector 0.8.0 README](../../evals/public/sources/pgvector.txt), canonical characters 5795–5836.

> there isn’t a training step like IVFFlat.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q38 — identifier (holdout)

Question: What tradeoff does increasing ef_construction make?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `pgvector:span-4` — [pgvector 0.8.0 README](../../evals/public/sources/pgvector.txt), canonical characters 7158–7264.

> A higher value of `ef_construction` provides better recall at the cost of index build time / insert speed.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q39 — paraphrase (tuning)

Question: How can a production vector index be built without blocking writes?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `pgvector:span-5` — [pgvector 0.8.0 README](../../evals/public/sources/pgvector.txt), canonical characters 19792–19873.

> In production environments, create indexes concurrently to avoid blocking writes.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q40 — paraphrase (holdout)

Question: What query shape is required to use a vector distance index?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `pgvector:span-6` — [pgvector 0.8.0 README](../../evals/public/sources/pgvector.txt), canonical characters 26668–26819.

> The query needs to have an `ORDER BY` and `LIMIT`, and the `ORDER BY` must be the result of a distance operator (not an expression) in ascending order.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q41 — scope (holdout)

Question: Can I return the response before some follow-up work finishes?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": ["web"], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

Gold `background-tasks:span-1` — [FastAPI 0.115.0 background tasks](../../evals/public/sources/background-tasks.txt), canonical characters 93–274.

> This is useful for operations that need to happen after a request, but that the client doesn't really have to be waiting for the operation to complete before receiving the response.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q42 — scope (holdout)

Question: Is vector retrieval exact or approximate before an index is added?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": ["database"], "types": ["source", "note"]}`.

Gold `pgvector:span-1` — [pgvector 0.8.0 README](../../evals/public/sources/pgvector.txt), canonical characters 5183–5274.

> By default, pgvector performs exact nearest neighbor search, which provides perfect recall.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q43 — scope (holdout)

Question: Where could I initialize a model shared by application requests?

Workspace: `public-research`. Labeled answerable: `True`.

Permitted search filters: `{"collection_ids": [], "source_ids": ["lifespan"], "tag_ids": [], "types": ["source", "note"]}`.

Gold `lifespan:span-1` — [FastAPI 0.115.0 lifespan](../../evals/public/sources/lifespan.txt), canonical characters 894–934.

> loading a shared machine learning model.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q44 — no-answer (holdout)

Question: What durability guarantee does the tutorial give for BackgroundTasks after a server crash?

Workspace: `public-research`. Labeled answerable: `False`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

No gold passage: inspect the full permitted corpus before accepting this negative label.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q45 — no-answer (holdout)

Question: What price does FastAPI charge per request?

Workspace: `public-research`. Labeled answerable: `False`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

No gold passage: inspect the full permitted corpus before accepting this negative label.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q46 — no-answer (holdout)

Question: What are the library authors' home addresses?

Workspace: `public-research`. Labeled answerable: `False`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

No gold passage: inspect the full permitted corpus before accepting this negative label.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q47 — no-answer (holdout)

Question: How does this corpus explain automatic handwriting recognition?

Workspace: `public-research`. Labeled answerable: `False`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

No gold passage: inspect the full permitted corpus before accepting this negative label.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q48 — scope (holdout)

Question: What is the vector distance index query shape?

Workspace: `public-research`. Labeled answerable: `False`.

Permitted search filters: `{"collection_ids": ["web"], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

No gold passage: inspect the full permitted corpus before accepting this negative label.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q49 — scope (holdout)

Question: What WebSocket exception reports disconnected clients?

Workspace: `public-research`. Labeled answerable: `False`.

Permitted search filters: `{"collection_ids": [], "source_ids": ["pgvector"], "tag_ids": [], "types": ["source", "note"]}`.

No gold passage: inspect the full permitted corpus before accepting this negative label.

Reviewer judgment / alternative evidence / notes: _pending_.

## Q50 — scope (holdout)

Question: How do lifespan callbacks load machine learning models?

Workspace: `public-isolated`. Labeled answerable: `False`.

Permitted search filters: `{"collection_ids": [], "source_ids": [], "tag_ids": [], "types": ["source", "note"]}`.

No gold passage: inspect the full permitted corpus before accepting this negative label.

Reviewer judgment / alternative evidence / notes: _pending_.
