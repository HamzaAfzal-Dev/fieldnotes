# Cache notes

This is a synthetic reader-cache design note for Lark.

The server caches a source view by workspace ID, source generation ID, and authorization scope.

Deleting a source removes its visibility immediately. Cached quotations must not be served after access is revoked.

A cache expiration time alone is not a guarantee of immediate revocation. Strict revocation requires an authorization check or an explicitly revocable access path.

This note does not provide a measured cache hit rate, database latency, or cloud bill.
