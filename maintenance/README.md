# Maintenance Skills per Crate — HuGR Arsenal

> **Purpose**: Comprehensive operational guides for each domain/crate in the HuGR Arsenal. These are living documents — update them as you learn.

> **Audience**: Engineers maintaining, extending, or debugging the crates. Written by practitioners, for practitioners.

> **Philosophy**: *Every crate deserves a manual written by someone who has felt the pain of operating it.*

---

## Domain Index

| Domain | Crates | Status | Last Updated |
|--------|--------|--------|--------------|
| [Auth](../docs/maintenance/auth.md) | 9 crates | ✅ Complete | 2026-09-04 |
| [Billing](../docs/maintenance/billing.md) | 1 crate | ✅ Complete | 2026-09-04 |
| [Cache](../docs/maintenance/cache.md) | 3 crates | ✅ Complete | 2026-09-04 |
| [Compliance](../docs/maintenance/compliance.md) | 1 crate | ✅ Complete | 2026-09-04 |
| [Data](../docs/maintenance/data.md) | 19 crates | ✅ Complete | 2026-09-04 |
| [Events](../docs/maintenance/events.md) | 13 crates | ✅ Complete | 2026-09-04 |
| [Jobs](../docs/maintenance/jobs.md) | 3 crates | ✅ Complete | 2026-09-04 |
| [Observability](../docs/maintenance/observability.md) | 15 crates | ✅ Complete | 2026-09-04 |
| [Security](../docs/maintenance/security.md) | 7 crates | ✅ Complete | 2026-09-04 |
| [Resiliency](../docs/maintenance/resiliency.md) | 18 crates | ✅ Complete | 2026-09-04 |
| [Security](../docs/maintenance/security.md) | 7 crates | ✅ Complete | 2026-09-04 |
| [Flags](../docs/maintenance/flags.md) | 1 crate | ✅ Complete | 2026-09-04 |
| [LLM](../docs/maintenance/llm.md) | 1 crate | ✅ Complete | 2026-09-04 |
| [Cost](../docs/maintenance/cost.md) | 1 crate | ✅ Complete | 2026-09-04 |
| [Policy](../docs/maintenance/policy.md) | 1 crate | ✅ Complete | 2026-09-04 |

---

## Universal Principles (Apply to ALL Crates)

### 1. Contract-First Evolution
```bash
# Before ANY change:
# 1. Read the crate's CONTRACT.md (or .contract.json if exists)
# 2. Run: python -m engine.audit.contract_check --crate <crate-name>
# 3. If contract check passes → proceed. If not → STOP.
```

### 2. Determinism is Non-Negotiable
```python
# Every crate must satisfy:
# 1. Deterministic output for same inputs
# 2. No hidden global state
# 3. Explicit dependency injection
# 4. Pure functions where possible
```

### 3. Observability by Default
```python
# Every crate MUST emit:
# - Structured logs (JSON, with correlation_id)
# - Metrics (RED: Rate, Errors, Duration)
# - Traces (OpenTelemetry spans)
# - Health checks (liveness + readiness)
```

### 4. Security by Default
```python
# Every crate MUST:
# - Validate all inputs at boundaries
# - Use typed settings (pydantic-settings)
# - Fail fast on config errors
# - Never log secrets (use `SecretStr`)
# - Encrypt at rest, TLS in transit
```

---

## How to Use This Guide

1. **Read the domain-specific guide** for your crate
2. **Follow the checklists** before making changes
6. **Update this guide** when you discover something new
7. **Share learnings** — PR the maintenance skill when you learn something hard

---

## Quick Reference: Crate → Maintenance Skill Mapping

| Crate | Maintenance Skill |
|-------|-------------------|
| `AuthorizationCodeFlow` | [auth.md](../docs/maintenance/auth.md#authorizationcodeflow) |
| `CurrentPrincipal` | [auth.md](../docs/maintenance/auth.md#currentprincipal) |
| `RequestGuard` | [auth.md](../docs/maintenance/auth.md#requestguard) |
| `SessionStore` | [auth.md](../docs/maintenance/auth.md#sessionstore) |
| `TokenIntrospector` | [auth.md](../docs/maintenance/auth.md#tokenintrospector) |
| `TotpVerifier` | [auth.md](../docs/maintenance/auth.md#totpverifier) |
| `WebAuthnAuthenticator` | [auth.md](../docs/maintenance/auth.md#webauthnauthenticator) |
| `FeatureFlagCache` | [auth.md](../docs/maintenance/auth.md#featureflagcache) |
| `Billing` | [billing.md](../docs/maintenance/billing.md) |
| `KeyValueBucket` | [cache.md](../docs/maintenance/cache.md#keyvaluebucket) |
| `DistributedLock` | [cache.md](../docs/maintenance/cache.md#distributedlock) |
| `SessionCache` | [cache.md](../docs/maintenance/cache.md#sessioncache) |
| `Aggregate` | [data.md](../docs/maintenance/data.md#aggregate) |
| `AntiCorruptionLayer` | [data.md](../docs/maintenance/data.md#anticorruptionlayer) |
| `BoundedContext` | [data.md](../docs/maintenance/data.md#boundedcontext) |
| `ChangeDataCapture` | [data.md](../docs/maintenance/data.md#changedatacapture) |
| `ConfigBinding` | [data.md](../docs/maintenance/data.md#configbinding) |
| `DataMapper` | [data.md](../docs/maintenance/data.md#datamapper) |
| `DiContainer` | [data.md](../docs/maintenance/data.md#dicontainer) |
| `IdentityMap` | [data.md](../docs/maintenance/data.md#identitymap) |
| `LegalHold` | [data.md](../docs/maintenance/data.md#legalhold) |
| `LifetimeScope` | [data.md](../docs/maintenance/data.md#lifetimescope) |
| `MaterializedView` | [data.md](../docs/maintenance/data.md#materializedview) |
| `OptimisticConcurrency` | [data.md](../docs/maintenance/data.md#optimisticconcurrency) |
| `PiiClassification` | [data.md](../docs/maintenance/data.md#piiclassification) |
| `Repository` | [data.md](../docs/maintenance/data.md#repository) |
| `ShardedCounter` | [data.md](../docs/maintenance/data.md#shardedcounter) |
| `Specification` | [data.md](../docs/maintenance/data.md#specification) |
| `TransactionalBatch` | [data.md](../docs/maintenance/data.md#transactionalbatch) |
| `UnitOfWork` | [data.md](../docs/maintenance/data.md#unitofwork) |
| `ValueObject` | [data.md](../docs/maintenance/data.md#valueobject) |
| `CausalReorderBuffer` | [events.md](../docs/maintenance/events.md#causalreorderbuffer) |
| `DeadLetterRoute` | [events.md](../docs/maintenance/events.md#deadletterroute) |
| `DomainEvent` | [events.md](../docs/maintenance/events.md#domainevent) |
| `EventEnvelope` | [events.md](../docs/maintenance/events.md#eventenvelope) |
| `EventSourcedStore` | [events.md](../docs/maintenance/events.md#eventsourcedstore) |
| `EventStream` | [events.md](../docs/maintenance/events.md#eventstream) |
| `IdempotentConsumer` | [events.md](../docs/maintenance/events.md#idempotentconsumer) |
| `InboxDeduplicator` | [events.md](../docs/maintenance/events.md#inboxdeduplicator) |
| `PubSub` | [events.md](../docs/maintenance/events.md#pubsub) |
| `SagaOrchestrator` | [events.md](../docs/maintenance/events.md#sagaorchestrator) |
| `StreamSubject` | [events.md](../docs/maintenance/events.md#streamsubject) |
| `TopicBus` | [events.md](../docs/maintenance/events.md#topicbus) |
| `TransactionalOutbox` | [events.md](../docs/maintenance/events.md#transactionaloutbox) |
| `ActivityCall` | [jobs.md](../docs/maintenance/jobs.md#activitycall) |
| `DurableTimer` | [jobs.md](../docs/maintenance/jobs.md#durabletimer) |
| `WorkflowRun` | [jobs.md](../docs/maintenance/jobs.md#workflowrun) |
| `AccessLog` | [observability.md](../docs/maintenance/observability.md#accesslog) |
| `CardinalityGuard` | [observability.md](../docs/maintenance/observability.md#cardinalityguard) |
| `CorrelationContext` | [observability.md](../docs/maintenance/observability.md#correlationcontext) |
| `CorrelationId` | [observability.md](../docs/maintenance/observability.md#correlationid) |
| `ErrorSink` | [observability.md](../docs/maintenance/observability.md#errorsink) |
| `EventBus` | [observability.md](../docs/maintenance/observability.md#eventbus) |
| `HealthProbe` | [observability.md](../docs/maintenance/observability.md#healthprobe) |
| `HistogramBuckets` | [observability.md](../docs/maintenance/observability.md#histogrambuckets) |
| `LifecycleHook` | [observability.md](../docs/maintenance/observability.md#lifecyclehook) |
| `LlmTrace` | [observability.md](../docs/maintenance/observability.md#llmtrace) |
| `MetricMeter` | [observability.md](../docs/maintenance/observability.md#metricmeter) |
| `ResourceDescriptor` | [observability.md](../docs/maintenance/observability.md#resourcedescriptor) |
| `SamplingPolicy` | [observability.md](../docs/maintenance/observability.md#samplingpolicy) |
| `SemanticAttributes` | [observability.md](../docs/maintenance/observability.md#semanticattributes) |
| `StructuredLogger` | [observability.md](../docs/maintenance/observability.md#structuredlogger) |
| `TelemetryExporter` | [observability.md](../docs/maintenance/observability.md#telemetryexporter) |
| `Tracer` | [observability.md](../docs/maintenance/observability.md#tracer) |
| `ContentSecurityPolicy` | [security.md](../docs/maintenance/security.md#contentsecuritypolicy) |
| `CryptoEnvelope` | [security.md](../docs/maintenance/security.md#cryptoenvelope) |
| `CsrfGuard` | [security.md](../docs/maintenance/security.md#csrfguard) |
| `InputValidator` | [security.md](../docs/maintenance/security.md#inputvalidator) |
| `OutputEncoder` | [security.md](../docs/maintenance/security.md#outputencoder) |
| `PasswordHasher` | [security.md](../docs/maintenance/security.md#passwordhasher) |
| `SecretsVault` | [security.md](../docs/maintenance/security.md#secretsvault) |
| `SignatureVerifier` | [security.md](../docs/maintenance/security.md#signatureverifier) |
| `ContentSecurityPolicy` | [resiliency.md](../docs/maintenance/resiliency.md#contentsecuritypolicy) |
| `CryptoEnvelope` | [resiliency.md](../docs/maintenance/resiliency.md#cryptoenvelope) |
| `CsrfGuard` | [resiliency.md](../docs/maintenance/resiliency.md#csrfguard) |
| `InputValidator` | [resiliency.md](../docs/maintenance/resiliency.md#inputvalidator) |
| `OutputEncoder` | [resiliency.md](../docs/maintenance/resiliency.md#outputencoder) |
| `PasswordHasher` | [resiliency.md](../docs/maintenance/resiliency.md#passwordhasher) |
| `SecretsVault` | [resiliency.md](../docs/maintenance/resiliency.md#secretsvault) |
| `SignatureVerifier` | [resiliency.md](../docs/maintenance/resiliency.md#signatureverifier) |
| `FeatureFlagCache` | [flags.md](../docs/maintenance/flags.md) |
| `LlmTrace` | [llm.md](../docs/maintenance/llm.md) |
| `CostTracker` | [cost.md](../docs/maintenance/cost.md) |
| `PolicyEngine` | [policy.md](../docs/maintenance/policy.md) |

---

## Contributing to Maintenance Skills

```bash
# 1. Make your change
# 2. Update the relevant .md file
# 3. Run: python -m engine.audit.contract_check --quiet
# 4. If green → PR
# 5. If red → fix contract, then PR
```

---

*Last updated: 2026-09-04 | Maintained with ❤️ by the HuGR team*