# Queue notes

This is a synthetic design note about the fictional Lark service.

Lark accepts at-least-once delivery. A job may be delivered again after a worker crash.

An idempotency key identifies the intended operation. Repeated delivery with the same key must not create a second visible result.

The queue retries temporary failures up to four attempts. A malformed document is a terminal failure until the input is corrected.

A lease token prevents a worker with an expired lease from publishing. Network calls happen outside the database transaction.

Publication checks the current source revision and its deletion tombstone. A deleted source must never be restored by a late worker.
