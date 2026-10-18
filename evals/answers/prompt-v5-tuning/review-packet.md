# Fixed answer review packet

Review all claims AND limitations against the actual cited evidence.
Do not use withheld documents, expected wording or token overlap as proof of support.
A partly unsupported sentence fails as a whole. Preserve qualifications, attribution, scope and disagreement.
Assess responsiveness and required facets separately from factual support. Valid abstention is not an answerable-case success.
Review is manual and not independent human adjudication when the reviewer is an agent.

Run digest: `8a3dc00f7b05a3bc66b9a0715f2e2cb8ad34a1f027e6815825d92777b2cbccfe`.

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
      "text": "Cedar revision 1 retains application event logs for seven days after ingestion.",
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
      "text": "The Iris event-log retention period is fourteen days after ingestion.",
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
      "text": "The adopted Seabright worker lease lasts forty-five seconds.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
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
      "text": "A stale revision returns 412.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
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
      "text": "The clock starts for the seven-day Cedar event-log period seven days after ingestion.",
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
      "text": "Seabright does not guarantee exactly-once delivery.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": "These rules do not promise exactly-once delivery."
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
      "text": "Repeated creates with the same workspace, actor, key and payload return the existing job.",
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
      "text": "Before Seabright can publish work, both the current lease token and the current source revision must match.",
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
      "text": "retry_after_ms is an integer delay in milliseconds before a caller may try again.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "lease_until is the UTC timestamp when a worker lease expires.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "Neither field is a count of retries. The worker may attempt a task at most three times.",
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
      "text": "The If-Match header carries a saved revision identifier for the synthetic note API.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "A missing If-Match header returns a 428 status code.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "A stale revision (i.e., an outdated revision identifier) returns a 412 status code.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "A successful save returns a new immutable revision identifier.",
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
null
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
      "text": "Reviewer A recommends retaining pilot logs for seven days to reduce stored data.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": "Reviewer A recommends retaining pilot logs for seven days to reduce stored data."
    },
    {
      "text": "Reviewer B recommends retaining pilot logs for thirty days to support investigations.",
      "evidence_ids": [
        "E2"
      ],
      "exact_quote": "Reviewer B recommends retaining pilot logs for thirty days to support investigations."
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
      "text": "The adopted Seabright lease is not the same as the authored proposal.",
      "evidence_ids": [
        "E1",
        "E2"
      ],
      "exact_quote": null
    },
    {
      "text": "The authored proposal proposes a sixty-second worker lease for Seabright.",
      "evidence_ids": [
        "E2"
      ],
      "exact_quote": null
    },
    {
      "text": "The adopted contract specifies a forty-five-second worker lease for Seabright.",
      "evidence_ids": [
        "E1"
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
      "text": "Laboratory A reported 90 correct classifications for the synthetic Ember filter on a fixed set of one hundred samples.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    },
    {
      "text": "Laboratory B reported 80 correct classifications for the synthetic Ember filter on the same fixed set of one hundred samples.",
      "evidence_ids": [
        "E2"
      ],
      "exact_quote": null
    },
    {
      "text": "Laboratory A recommends the filter for the evaluated sample set, while Laboratory B recommends further testing before adoption.",
      "evidence_ids": [
        "E1",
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
  "status": "complete",
  "claims": [
    {
      "text": "Iris log storage costs are not reported by the policy.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
    }
  ],
  "limitations": []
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
      "text": "Larch measured 12 millimetres of rain in April and 20 millimetres in May, but no June observation is provided.",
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
  "status": "complete",
  "claims": [
    {
      "text": "Aster was manufactured by the manufacturer reported in the evidence.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": "The Aster sensor samples at 512 hertz and uses a four-millisecond integration window. The configuration sheet reports no measured reliability, medical suitability, or manufacturing location."
    }
  ],
  "limitations": []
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
      "text": "The synthetic import limit is 2,000,000 UTF-8 bytes per file, not Unicode characters.",
      "evidence_ids": [
        "E1"
      ],
      "exact_quote": null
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
