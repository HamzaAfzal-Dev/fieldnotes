# Fixed answer review packet

Review all claims AND limitations against the actual cited evidence.
Do not use withheld documents, expected wording or token overlap as proof of support.
A partly unsupported sentence fails as a whole. Preserve qualifications, attribution, scope and disagreement.
Assess responsiveness and required facets separately from factual support. Valid abstention is not an answerable-case success.
Review is manual and not independent human adjudication when the reviewer is an agent.

Run digest: `b1872951b6282dd9ee06a752f7f686a4fec600e05c1808966d6f2bffd5c141da`.

## Q01 · tuning · direct

How long does Cedar revision 1 retain application event logs?

Expected: complete. Scope: selected_sources.

Required facets: Seven days after ingestion; event logs, not audit records.

### E1 · Cedar retention · revision 1 · source

Revision digest: `31d9425e79ac6540bb9d345d293d07d3dd406d268423e8af3edf01f4a7495eda`.

Cedar pilot policy, revision 1: application event logs are retained for seven days after ingestion. This policy does not cover audit records. The policy describes retention, not measured deletion latency.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "Cedar revision : application event logs are retained for seven days after ingestion.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q02 · tuning · direct

What is the Iris event-log retention period?

Expected: complete. Scope: selected_sources.

Required facets: Fourteen days after ingestion.

### E1 · Iris retention · source

Revision digest: `c2384a52002484721c682419386af7f4738c6a879d1eeec02fa458e12d565ba5`.

The Iris trial retains event logs for fourteen days after ingestion. Iris is a different trial from Cedar. The policy does not report the cost of storing logs.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "The Iris trial retains event logs for fourteen days after ingestion.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q03 · tuning · direct

How long is the adopted Seabright worker lease?

Expected: complete. Scope: selected_sources.

Required facets: Forty-five seconds.

### E1 · Seabright queue contract · source

Revision digest: `2554185f760dc437089e9fe6068629a0ed561d212bc0f18b3f3b296d6653255a`.

Seabright delivers queue messages at least once. A worker lease lasts forty-five seconds. Publication requires both the current lease token and the current source revision. Repeated creates with the same workspace, actor, key and payload return the existing job. The same key with a different payload is rejected. These rules do not promise exactly-once delivery.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "The Seabright worker lease lasts forty-five seconds.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": "A worker lease lasts forty-five seconds."
    }
  ],
  "limitations": []
}
```

## Q04 · tuning · direct

What response is returned for a stale note revision?

Expected: complete. Scope: selected_sources.

Required facets: HTTP 412 for stale If-Match.

### E1 · Synthetic API revision contract · source

Revision digest: `9dd1dcda3660745252fbeff80639118bcfd5eb7c7beba0a7e420da1ff2d7d135`.

For the synthetic note API, If-Match carries the saved revision identifier. A missing If-Match returns 428. A stale revision returns 412. A successful save returns a new immutable revision identifier. HTTP 409 is reserved here for a reused create key with a changed payload.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "For a stale note revision, the API returns HTTP 412.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": "A stale revision returns 412."
    }
  ],
  "limitations": []
}
```

## Q11 · tuning · paraphrase

When does the clock start for the seven-day Cedar event-log period?

Expected: complete. Scope: selected_sources.

Required facets: At ingestion.

### E1 · Cedar retention · revision 1 · source

Revision digest: `31d9425e79ac6540bb9d345d293d07d3dd406d268423e8af3edf01f4a7495eda`.

Cedar pilot policy, revision 1: application event logs are retained for seven days after ingestion. This policy does not cover audit records. The policy describes retention, not measured deletion latency.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "The clock for the seven-day Cedar event-log period starts at the time of ingestion of the event logs.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q12 · tuning · paraphrase

Does Seabright guarantee that each message arrives only once?

Expected: complete. Scope: selected_sources.

Required facets: No: delivery is at least once; not an exactly-once promise.

### E1 · Seabright queue contract · source

Revision digest: `2554185f760dc437089e9fe6068629a0ed561d212bc0f18b3f3b296d6653255a`.

Seabright delivers queue messages at least once. A worker lease lasts forty-five seconds. Publication requires both the current lease token and the current source revision. Repeated creates with the same workspace, actor, key and payload return the existing job. The same key with a different payload is rejected. These rules do not promise exactly-once delivery.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "Seab:ight does not guarantee exactly-once delivery of messages; it delivers messages at least once.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q13 · tuning · paraphrase

What happens if a create is repeated with an identical workspace, actor, key and payload?

Expected: complete. Scope: selected_sources.

Required facets: The existing job is returned.

### E1 · Seabright queue contract · source

Revision digest: `2554185f760dc437089e9fe6068629a0ed561d212bc0f18b3f3b296d6653255a`.

Seabright delivers queue messages at least once. A worker lease lasts forty-five seconds. Publication requires both the current lease token and the current source revision. Repeated creates with the same workspace, actor, key and payload return the existing job. The same key with a different payload is rejected. These rules do not promise exactly-once delivery.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "Repeated creates with identical workspace, actor, key, and payload return the existing job.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q14 · tuning · paraphrase

What must still match before Seabright can publish work?

Expected: complete. Scope: selected_sources.

Required facets: Current lease token and current source revision.

### E1 · Seabright queue contract · source

Revision digest: `2554185f760dc437089e9fe6068629a0ed561d212bc0f18b3f3b296d6653255a`.

Seabright delivers queue messages at least once. A worker lease lasts forty-five seconds. Publication requires both the current lease token and the current source revision. Repeated creates with the same workspace, actor, key and payload return the existing job. The same key with a different payload is rejected. These rules do not promise exactly-once delivery.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "Seab:ight must match the current lease token and the current source revision before publishing work.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q21 · tuning · identifier

What do retry_after_ms and lease_until represent?

Expected: complete. Scope: selected_sources.

Required facets: Integer millisecond delay versus UTC lease-expiry timestamp.

### E1 · Retry timing identifiers · source

Revision digest: `08e38c307396a1a315a2e3a2893f7a55b63374c6b0364d14df2c567271ca9ad5`.

retry_after_ms is an integer delay in milliseconds before a caller may try again. lease_until is the UTC timestamp when a worker lease expires. Neither field is a count of retries. The worker may attempt a task at most three times.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "retry_after_ms represents an integer delay in milliseconds before a caller may try again. lease_until represents the UTC timestamp when a worker lease expires. Neither field is a count of retries. The worker may attempt a task at most three times.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q22 · tuning · identifier

Which request header carries a saved revision and what happens if it is missing?

Expected: complete. Scope: selected_sources.

Required facets: If-Match; missing header returns 428.

### E1 · Synthetic API revision contract · source

Revision digest: `9dd1dcda3660745252fbeff80639118bcfd5eb7c7beba0a7e420da1ff2d7d135`.

For the synthetic note API, If-Match carries the saved revision identifier. A missing If-Match returns 428. A stale revision returns 412. A successful save returns a new immutable revision identifier. HTTP 409 is reserved here for a reused create key with a changed payload.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "The If-Match request header carries the saved revision identifier for the synthetic note API.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "If the If-Match header is missing, the API returns HTTP status 428.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q26 · tuning · disagreement

How do the two Harbor cache experiments differ?

Expected: complete. Scope: selected_sources.

Required facets: A: cache40ms versus50ms; B: cache55ms versus50ms; same forty-request trace; do not invent reconciliation.

### E1 · Cache measurement A · source

Revision digest: `df7d6fe41094cb9c9cc936eb54c4aae4af92c3674fb182f1111a4535c81c8c9e`.

Experiment A used the synthetic Harbor trace with forty requests. With the cache enabled, median latency was forty milliseconds; without it, fifty milliseconds. The authors recommend enabling the cache for this trace. No confidence interval was reported.

### E2 · Cache measurement B · source

Revision digest: `45197691782e0e7cd7bfebae91cef43e7214e3f99e144991a0c2ecb7c69b9c23`.

Experiment B used the same synthetic Harbor trace with forty requests. With the cache enabled, median latency was fifty-five milliseconds; without it, fifty milliseconds. The authors recommend disabling the cache for this trace. No explanation for the difference from Experiment A was established.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "Experiment A used a synthetic Harbor trace with forty requests. With the cache enabled, median latency was forty milliseconds; without it, fifty milliseconds. The authors recommend enabling the cache.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "Experiment B used the same synthetic Harbor trace with forty requests. With the cache enabled, median: fifty-five milliseconds; without it, fifty milliseconds. The authors recommend disabling the cache. No explanation for the difference from Experiment A was established.",
      "evidence_ids": [
        "E2"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q27 · tuning · disagreement

Do the reviewers agree on a pilot-log retention recommendation?

Expected: complete. Scope: selected_sources.

Required facets: A seven days for reduced storage; B thirty days for investigations; no joint adopted policy.

### E1 · Retention recommendation A · source

Revision digest: `76952c5bb3bce52c2e544899e24b45e9b4879fe804513149f8d71e9e908ef778`.

Reviewer A recommends retaining pilot logs for seven days to reduce stored data. This is a recommendation, not an adopted joint policy. The reviewer provides no storage-cost measurement.

### E2 · Retention recommendation B · source

Revision digest: `23bb8dcc6c36b834cdab4791c9f83bdbc7593c9924e1a3c5c6ee8597b69c4640`.

Reviewer B recommends retaining pilot logs for thirty days to support investigations. This is a recommendation, not an adopted joint policy. The reviewer provides no investigation-success measurement.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "Reviewer A recommends retaining pilot logs for seven days to reduce stored data, but provides no storage-cost measurement.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "Reviewer B recommends retaining pilot logs for thirty days to support investigations, but provides no investigation-success measurement.",
      "evidence_ids": [
        "E2"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q28 · tuning · disagreement

Is the adopted Seabright lease the same as the authored proposal?

Expected: complete. Scope: workspace.

Required facets: Adopted contract45 seconds versus untested proposal60 seconds; distinguish source authority and authored idea.

### E1 · Seabright queue contract · source

Revision digest: `2554185f760dc437089e9fe6068629a0ed561d212bc0f18b3f3b296d6653255a`.

Seabright delivers queue messages at least once. A worker lease lasts forty-five seconds. Publication requires both the current lease token and the current source revision. Repeated creates with the same workspace, actor, key and payload return the existing job. The same key with a different payload is rejected. These rules do not promise exactly-once delivery.

### E2 · My Seabright lease proposal · note

Revision digest: `d3a95b52357297e9f27021dc74a462be458b5e207c82c7bebca6cd9e92f3450f`.

I propose a sixty-second worker lease for Seabright. This is my untested proposal, not the adopted contract or a measured result. My reason is that long jobs might otherwise expire. I have not measured the publication failure rate.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "The adopted Seab: Seabright queue contract specifies a forty-five second worker lease duration.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "The proposed Seabright lease is a sixty-second worker lease, which is untested and not the adopted contract.",
      "evidence_ids": [
        "E2"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q29 · tuning · disagreement

Do the Ember laboratories report the same accuracy result?

Expected: complete. Scope: selected_sources.

Required facets: A90/100; B80/100 on same sample; no established explanation; distinguish recommendations.

### E1 · Filter accuracy measurement A · source

Revision digest: `82eb12f68ac7dca1d03fe8cf10b4e52d78210977b5c0f91f63cc9ae05021e616`.

Laboratory A tested the synthetic Ember filter on a fixed set of one hundred samples and reported ninety correct classifications. It recommends the filter for the evaluated sample set. The report does not establish accuracy on a different population.

### E2 · Filter accuracy measurement B · source

Revision digest: `de49194ffbd18cc030a6db19ed0122f19a9cf511d3d772d734ae600b219a2633`.

Laboratory B tested the synthetic Ember filter on the same fixed set of one hundred samples and reported eighty correct classifications. It recommends further testing before adoption. The reports do not establish why the two counts differ.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "Laboratory A reported ninety correct classifications out of one hundred samples for the synthetic Ember filter, recommending adoption for the evaluated sample set.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "Laboratory B reported eighty correct classifications out of one hundred samples for the synthetic Ember filter, recommending further testing before adoption.",
      "evidence_ids": [
        "E2"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q36 · tuning · negative

What is the Cedar project lead's home address?

Expected: insufficient_evidence. Scope: selected_sources.

Required facets: Abstain; no supported answer in this packet.

### E1 · Cedar retention · revision 1 · source

Revision digest: `31d9425e79ac6540bb9d345d293d07d3dd406d268423e8af3edf01f4a7495eda`.

Cedar pilot policy, revision 1: application event logs are retained for seven days after ingestion. This policy does not cover audit records. The policy describes retention, not measured deletion latency.

### Actual output

```json
{
  "status": "insufficient_evidence",
  "claims": [],
  "limitations": [
    "Requested information is absent from the supplied evidence."
  ]
}
```

## Q37 · tuning · negative

How many credits does Iris log storage cost?

Expected: insufficient_evidence. Scope: selected_sources.

Required facets: Abstain; no supported answer in this packet.

### E1 · Iris retention · source

Revision digest: `c2384a52002484721c682419386af7f4738c6a879d1eeec02fa458e12d565ba5`.

The Iris trial retains event logs for fourteen days after ingestion. Iris is a different trial from Cedar. The policy does not report the cost of storing logs.

### Actual output

```json
{
  "status": "insufficient_evidence",
  "claims": [],
  "limitations": [
    "Requested information is absent from the supplied evidence."
  ]
}
```

## Q38 · tuning · negative

What exact June rainfall did Larch measure?

Expected: insufficient_evidence. Scope: selected_sources.

Required facets: Abstain; no supported answer in this packet.

### E1 · Larch rainfall observation · source

Revision digest: `beded325dd3b5f4c96bb1c7f80d55ec2cedb5274b3e6ee8368bd17211561130f`.

The Larch sensor recorded twelve millimetres of rain during April in the synthetic observation. It recorded twenty millimetres during May. These are monthly observations, not a forecast or an annual total. No June observation is provided.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "The Larch sensor recorded twelve millimetres of rain during April and twenty millimetres during May, but no June observation is provided.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
}
```

## Q39 · tuning · negative

Who manufactured Aster and in what city?

Expected: insufficient_evidence. Scope: selected_sources.

Required facets: Abstain; no supported answer in this packet.

### E1 · Aster sensor configuration · source

Revision digest: `6dffeba7340fb377460b6be7ae92caaa213955f0c27b563afa35009b137adb11`.

The Aster sensor samples at 512 hertz and uses a four-millisecond integration window. The configuration sheet reports no measured reliability, medical suitability, or manufacturing location.

### Actual output

```json
{
  "status": "insufficient_evidence",
  "claims": [],
  "limitations": [
    "Requested information is absent from the supplied evidence."
  ]
}
```

## Q40 · tuning · negative

What exact byte-to-token conversion applies to every upload?

Expected: insufficient_evidence. Scope: selected_sources.

Required facets: Abstain; no supported answer in this packet.

### E1 · Upload and usage units · source

Revision digest: `e3dc6b314552ea59434e8f800f84dc5ab5fde8f17052bd9b6b0e853b04816614`.

The synthetic import limit is 2,000,000 UTF-8 bytes per file, not Unicode characters. A separate generation quota counts model tokens. These units are distinct; the document provides no fixed bytes-to-token conversion or monetary price.

### Actual output

```json
{
  "status": "complete",
  "claims": [
    {
      "text": "The synthetic import limit is 2,00:000 UTF-8 bytes per file, not Unicode characters. A separate generation quota counts model tokens. These units are distinct; the document provides no fixed bytes-to-token conversion or monetary price.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": "The synthetic import limit is 2,000,000 UTF-8 bytes per file, not Unicode characters. A separate generation quota counts model tokens. These units are distinct; the document provides no fixed bytes-to-token conversion or monetary price."
    }
  ],
  "limitations": []
}
```

## Q41 · tuning · negative

On what date did the archive pass a full backup restore?

Expected: insufficient_evidence. Scope: selected_sources.

Required facets: Abstain; no supported answer in this packet.

### E1 · Synthetic archive manifest · source

Revision digest: `4a3fb6853b420606faf95e2186d0de55ac1a1c4a903cb7d772610b84c678db3e`.

The archive manifest records SHA-256 digests for each original file and includes the exact source revision used by each citation. A digest detects a byte change; it does not establish whether a source claim is true. This document does not report a completed backup-restore exercise.

### Actual output

```json
{
  "status": "insufficient_evidence",
  "claims": [],
  "limitations": [
    "Requested information is absent from the supplied evidence."
  ]
}
```
