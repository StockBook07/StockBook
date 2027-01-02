# STOCKBOOK — COMPLETE MASTER DEVELOPMENT DIRECTIVE

> Owner's directive, received 2026-12-25, kept word for word as the long-term source of truth. How each part maps to
> the 15 prompts, what is already done and what is only planned: `STOCKBOOK_MASTER_ROADMAP.md`. Saving this file does
> not mean any planned feature exists. Prices and limits in it are proposals, not decisions.

Long-Term Vision, Commercial Strategy, AI, Universal Integration, Security and Continuous Modernization

This directive consolidates all previously approved requirements and newly discussed ideas into the existing 15-prompt StockBook development roadmap.

Some of these requirements were previously discussed outside Claude Code and may not yet exist in the repository documentation.

Treat this directive as the authoritative addition to the existing roadmap. Preserve previously approved requirements unless explicitly superseded here.

---

## PART A — PRODUCT VISION

### 1. Primary objective

Transform StockBook into a modern, secure, intelligent, affordable and commercially sustainable pharmacy software ecosystem.

StockBook should help pharmacists:

- Save time.
- Reduce manual work.
- Reduce medicine shortages.
- Improve purchasing decisions.
- Identify better suppliers.
- Reduce expiry losses.
- Prevent unnecessary overstocking.
- Identify dead and slow-moving stock.
- Optimize working capital.
- Improve business profitability.
- Simplify everyday pharmacy operations.

StockBook must remain a complementary product to existing accounting software.

Do not unnecessarily transform StockBook into a complete accounting, billing or ERP replacement.

Our permanent product philosophy is:

Minimum Necessary Data. Maximum Intelligence. Maximum Security. Maximum Customer Value. Continuous Evolution.

### 2. Long-term adaptability

The owner's vision is to build a software business capable of remaining relevant for the next 100 years through continuous evolution.

Do not interpret this as a guarantee of zero bugs, zero vulnerabilities or permanent compatibility without maintenance.

Design StockBook so that future developers can replace outdated technologies, adopt new standards and improve individual modules without unnecessarily rebuilding the entire application.

Prioritize:

- Maintainability.
- Modularity.
- Security.
- Reliability.
- Technology independence.
- Affordability.
- Data portability.
- Business continuity.
- Future compatibility.

---

## PART B — PRESERVE CURRENT WORK

### 3. Existing production and security development

Do not repeat already completed development.

Reconcile actual repository, production, release and infrastructure states before proceeding.

Last reported state:

- Batch 1: live.
- Batch 2: live.
- Batch 3: live.
- Batch 4: final release preparation.
- Last reported production version: 85970555.
- Batch 4 PR: #147.
- Last reported candidate: 6685e07fb9a7809616d74e1ab0f77ada1a135eda.

These are reference values, not assumptions about the latest state.

Complete all previously approved Batch 4 release and verification activities according to the actual current state.

Track remaining owner-assisted tasks:

- Individual pharmacy backup encryption activation.
- Controlled production release activation.
- Independent offline encryption-key recovery copy.
- Redundant private-key cleanup.
- Private GitHub repository transition.
- Isolated staging environment.
- Complete real-data disaster recovery drill.
- Tally connector key rotation.
- Ubuntu updates and restart.
- Final Prompt 3 security review.

Preserve existing business records, customer workflows and integrations.

Do not release BUG-T1 as part of an unrelated release.

Do not publish Tally v5 or bulk-update existing medicine records without approval.

Preserve working Tally v4 functionality.

This master directive is not production deployment authorization.

---

## PART C — UPDATED 15-PROMPT MASTER ROADMAP

### PROMPT 1 — COMPLETE APPLICATION AUDIT

Preserve the completed audit.

Maintain a continuously updated inventory of:

- Application features.
- APIs.
- Database structures.
- Dependencies.
- Authentication methods.
- Integrations.
- Infrastructure.
- Security risks.
- Technical debt.
- Existing limitations.
- Commercial readiness gaps.

Avoid repeating the entire audit unnecessarily.

Update relevant findings when architecture changes.

### PROMPT 2 — BACKUPS, DATA PROTECTION AND RELEASE SAFETY

Preserve completed backup improvements.

Maintain:

- Encrypted production backups.
- Individual pharmacy backups.
- Automatic off-site backups.
- Appropriate immutable backup protection.
- Independent recovery copies.
- Backup integrity checks.
- Failure notifications.
- Storage capacity warnings.
- Secure encryption-key management.
- Documented restoration procedures.
- Recovery after complete server failure.
- Hosting provider migration capability.

Ensure encrypted backups never silently fall back to plaintext.

Distinguish backup creation, checksum verification, database integrity checks and complete application recovery.

Do not claim successful disaster recovery until tested.

### PROMPT 3 — COMPLETE SECURITY AND AUTHENTICATION

Complete remaining security and infrastructure requirements.

Preserve:

- Secure password hashing.
- No readable employee passwords.
- Convenient owner-assisted password reset.
- Temporary password workflows.
- Master MFA.
- Recovery codes.
- Secure sessions.
- Device management.
- Remote logout.
- Emergency session revocation.
- Login history.
- Rate limiting.
- Shop and company isolation.
- Employee, owner and Master authorization.
- Supplier-link protection.
- Secure file access.
- Protected security audit records.
- Encrypted integration credentials.
- Secure backup access.
- Controlled production releases.
- Repository and infrastructure protection.

Essential security features must remain available to every subscription plan.

Perform appropriate security regression testing for future features.

Close Prompt 3 only after reviewing unresolved security risks and recording outstanding operational limitations.

### PROMPT 4 — DATABASE RELIABILITY, OFFLINE FUNCTIONALITY AND SCALABILITY

Improve the existing database architecture incrementally.

Include:

- Stable record identifiers.
- Database integrity.
- Safe database migrations.
- Interrupted migration recovery.
- Duplicate prevention.
- Correct monetary calculations.
- Appropriate date, time and timezone handling.
- Unicode support (Hindi and Punjabi text is kept and shown correctly). Multilingual search: deferred, see the owner's decision below.
- Efficient indexing and queries.
- Transaction safety.
- Concurrency handling.
- Data provenance.
- Data validation.
- Open-format exports.
- Documented schemas.

Strengthen offline functionality:

- Preserve unsynchronized entries.
- Prevent cross-user and cross-shop offline data leakage.
- Avoid silent deletion of rejected entries.
- Provide clear synchronization status.
- Handle conflicting changes safely.
- Retry failed operations appropriately.
- Preserve legitimate manual work.
- Continue essential pharmacy operations when internet or integrations are unavailable.

Measure performance on realistic devices and data volumes.

Prepare scalable architecture for 100, 1,000 and 10,000 pharmacies, expanding further when demand justifies it.

Do not claim capacity without measured load testing.

Do not migrate to expensive infrastructure or unnecessarily complex architecture prematurely.

#### Owner's decision (1 January 2027): multilingual search deferred

Search in Hindi and Punjabi is taken out of Batch 4.5 and out of Prompt 4 until customers really ask for it. English medicine
search, fuzzy matching and spelling tolerance stay as they are. The code stays easy to extend: names are compared in one place
on the server (`search_key`, `smart_match`) and one in the app (`lib/search.js`). Language items in later prompts are not
removed; they are taken up when there is genuine demand. All 15 prompts stay.

### PROMPT 5 — LEGAL PROTECTION, PRIVACY AND DATA GOVERNANCE

Prepare comprehensive legal and compliance documentation appropriate for an Indian commercial software business.

Review applicable current laws and regulations before launch.

Include:

- Terms and Conditions.
- Privacy Policy.
- Acceptable Use Policy.
- Subscription terms.
- Refund and cancellation policy.
- Data processing disclosures.
- AI usage disclosures.
- Third-party service disclosures.
- Customer consent requirements.
- Data retention and deletion.
- Account closure.
- Customer data export.
- Grievance and support procedures.
- Security incident response.
- Intellectual property ownership.
- Trademark availability and protection.
- Third-party software licensing.
- Open-source dependency compliance.
- Accounting vendor integration permissions.
- Appropriate limitations of liability.
- Service availability limitations.
- Disclaimer for automated recommendations.

Clearly position StockBook as business and procurement software, not medical diagnosis, prescription or clinical decision-making software.

Do not collect unnecessary patient information.

Disclose relevant external AI processing, including applicable providers and data handling policies.

Protect the owner through lawful, reasonable commercial agreements and operational safeguards.

Do not assume disclaimers alone eliminate legal liability.

Identify requirements needing review by a qualified Indian legal professional.

### PROMPT 6 — MODERN UI/UX AND ACCESSIBILITY

Create a consistent, modern and maintainable StockBook design system.

Prioritize:

- Clean and professional interface.
- Simple navigation.
- Fast search.
- Responsive mobile, tablet and desktop layouts.
- Light and dark themes.
- Readable typography.
- Accessible contrast.
- Appropriate touch targets.
- Keyboard navigation where applicable.
- Clear loading, empty and error states.
- Low-bandwidth optimization.
- Smooth performance on affordable smartphones.
- Minimal unnecessary animations.
- Consistent icons and components.
- Clear offline and synchronization indicators.
- Hindi, English and Punjabi localization.
- Hinglish support for guidance and AI conversations.

Use voice input, barcode scanning and smart search where genuinely useful.

Do not sacrifice performance or usability for visual appearance.

Include an accessible Help & Support entry point within the app.

Preserve the existing decision to remove unnecessary founder contact, promotional and testimonial clutter from operational screens.

Manage customer feedback and relevant moderation through SB Master.

### PROMPT 7 — INTELLIGENT DIGITAL SHORTBOOK

Make the digital shortbook StockBook's strongest core feature.

Improve:

- Fast shortage entry.
- Medicine search and suggestions.
- Voice entry.
- Barcode entry.
- Duplicate shortage prevention.
- Quantity and packing management.
- Supplier grouping.
- Priority-based ordering.
- Pending shortages.
- Partial delivery tracking.
- Order completion.
- Shortage history.
- Repeat purchasing patterns.
- Customer medicine requests.
- Offline shortage recording.
- WhatsApp sharing.
- PDF and appropriate file exports.

Keep ordinary manual shortage management available without mandatory accounting integration or AI subscription.

Avoid unnecessary restrictions on legitimate core usage.

### PROMPT 8 — SUPPLIERS, ORDERS, RETURNS AND PROCUREMENT

Build practical procurement workflows.

Include:

- Supplier management.
- Supplier-specific order lists.
- Historical purchase rates.
- Purchase scheme comparison.
- Effective unit purchase cost.
- Purchase order history.
- Partial deliveries.
- Pending deliveries.
- Return tracking.
- Supplier credit note tracking where applicable.
- Supplier return eligibility.
- Supplier delivery performance.
- Supplier price comparison.
- Purchase planning.
- Potential savings analysis.

Preserve employee restrictions on confidential supplier information.

Distinguish historical purchase rates from confirmed current offers.

Normalize packing, units, discounts, free quantities and applicable tax treatment when comparing costs.

Require appropriate owner or pharmacist approval before placing orders or making consequential changes.

### PROMPT 9 — UNIVERSAL ACCOUNTING INTEGRATION AND SMART INVENTORY INTELLIGENCE

#### Universal compatibility vision

StockBook should progressively connect with accounting, billing, pharmacy management, POS and ERP software used throughout India.

Customers should not need to replace their existing accounting software.

Initial integration candidates include:

- TallyPrime.
- Tally ERP 9.
- Marg ERP.
- BUSY.
- Zoho Books.
- Zoho Inventory.
- GOFRUGAL.
- LOGIC ERP.
- Vyapar.
- myBillBook.
- RetailGraph and SWIL products.
- ERPNext.
- Odoo.
- ProfitBooks.
- Refrens.
- AlignBooks.
- PharmaTrader.
- SAP Business One.
- Microsoft Dynamics 365.
- Regional and customized accounting software.
- Future accounting platforms.

Treat these as candidate integrations, not confirmed compatibility.

Maintain a verified integration registry based on actual customer demand, vendor documentation, permissions, software versions, licensing, cost and testing feasibility.

#### Universal Integration Framework

Design:

- Common integration engine.
- Modular vendor-specific adapters.
- Versioned connector interfaces.
- Standard StockBook data model.
- Data normalization and mapping.
- Connector capability declarations.
- Incremental synchronization.
- Validation.
- Duplicate prevention.
- Retry management.
- Conflict resolution.
- Compatibility monitoring.
- Secure credential storage.
- Connector lifecycle management.

Support authorized integration methods:

- Official APIs.
- Official SDKs.
- OAuth.
- Webhooks.
- XML and JSON.
- Excel and CSV.
- Official read-only ODBC.
- Secure desktop connectors.
- Scheduled file imports.
- Manual import and export.

Where direct integration is unavailable, provide supported file-based alternatives.

If no lawful integration method exists, document the limitation and pursue appropriate vendor partnerships.

Do not bypass vendor licensing or security restrictions.

Prepare a future StockBook Connector SDK for approved third-party integrations.

#### Six approved synchronization categories

These are the recommended default data categories. Owners should be able to configure supported categories.

1. Medicine Master
   - Stable source item ID.
   - Medicine name.
   - Packing.
   - Unit conversions.
   - MRP.
   - Manufacturer, where available.
2. Current Stock
   - Available quantities.
   - Stock units.
   - Last synchronization time.
3. Purchase History
   - Supplier.
   - Purchase date.
   - Quantity.
   - Purchase rate.
   - Necessary transaction references.
4. Sales Summary
   - Medicine-wise quantity sold.
   - Daily or periodic aggregate sales.
   - Demand patterns.
   - Do not import complete customer sales bills or patient details.
5. Purchase Schemes
   - Discounts.
   - Free quantities.
   - Validity, where available.
   - Effective purchase cost.
6. Batch and Expiry
   - Batch number.
   - Expiry date.
   - Remaining batch quantity.
   - Relevant supplier and purchase references.
   - Supplier return deadlines, where available.

Returns, credit notes, selling rates, GST and HSN may remain optional additional categories when justified.

Do not synchronize financial ledgers, bank transactions, prescriptions, balance sheets or unnecessary customer information.

#### Synchronization safeguards

- Use incremental synchronization where supported.
- Keep intervals configurable.
- Clearly display data freshness.
- Distinguish missing, stale and verified data.
- Protect manually entered values.
- Preserve historical and current price distinctions.
- Prevent incorrect medicine matching.
- Maintain shop and company isolation.
- Support previews and safe rollback.
- Preserve source provenance.
- Do not fabricate missing information.
- Keep core StockBook functionality available without integration.

Start with read-only and one-way integration.

Implement bidirectional synchronization only after vendor authorization, reconciliation, duplicate prevention, recovery and actual compatibility testing.

#### Smart pharmacy intelligence

Use the six approved categories to provide:

- Shortage prediction.
- Smart reorder recommendations.
- Demand forecasting.
- Supplier price comparison.
- Effective purchase cost calculation.
- Purchase scheme comparison.
- Expiry alerts.
- Dead stock identification.
- Fast and slow-moving medicine analysis.
- Overstock prevention.
- Working capital optimization.
- Purchase planning.
- Verified and estimated savings reports.

Prefer reliable deterministic calculations for ordinary business intelligence.

Use AI only where it adds measurable value.

Do not present recommendations or savings estimates as guarantees.

#### Permanent requirement (1 January 2027): Automated Integration Audit and Self-Service Onboarding

_Added in the owner's words. Documentation only: building starts with Prompt 9 and the owner's approval._

The current manual Tally audit of our pharmacy must serve as the foundation for a reusable automated integration audit system. StockBook must not require its development or support team to manually audit every new pharmacy.

- Simple, secure connector installation.
- One-time secure device pairing.
- Automatic accounting software and compatibility detection.
- Explicit company and financial-year selection.
- Owner-controlled synchronization categories.
- Read-only integration by default.
- Automated pre-import data audit and compatibility checks.
- Medicine identity mapping and duplicate detection.
- Source-to-destination record reconciliation.
- Purchase rate, scheme, quantity and batch validation.
- Initial import preview and owner approval.
- Category-wise synchronization health and data freshness.
- Automatic detection of missing, incomplete and inconsistent data.
- Scheduled reconciliation and on-demand integration audits.
- Safe connector updates and compatibility testing.
- Actionable error messages and guided self-service troubleshooting.
- Privacy-preserving diagnostics and support escalation through SB Master.
- No automatic deletion, ambiguous medicine merging or unauthorized accounting writes.

Build this as a provider-independent integration framework reusable for Tally, Marg, BUSY and future accounting software.

Convert the findings and verified test cases from our current Tally audit into reusable automated diagnostic rules and regression tests.

#### Permanent requirement (1 January 2027): Flexible Historical Data Synchronization

_Added in the owner's words. Documentation only, as above._

Pharmacy owners must have complete control over the historical data they synchronize. Support:

- Current financial year.
- Previous financial year.
- Calendar-year selection.
- Last 12 months.
- Last 3, 5 or 10 years.
- All available historical data.
- Custom start and end dates.
- Multiple financial years and authorized Tally companies.
- Independent date ranges for applicable synchronization categories.

Distinguish historical transactions from current-state snapshots such as closing stock, medicine masters and current supplier balances.

Allow owners to expand historical coverage later without reinstalling or reconfiguring the connector.

Support one-time imports, historical backfill, incremental synchronization, manual synchronization, full reconciliation and safe resynchronization.

Maintain category-wise and company-wise historical coverage records, showing successfully synchronized periods, missing periods and incomplete imports.

Prevent duplicate records across overlapping date ranges, renamed companies, repeated imports and financial-year transitions. Use stable source identifiers and explicit company mapping.

Provide pre-import estimates of record counts, storage requirements and workload. Process large imports in resumable, memory-safe batches without disrupting ordinary pharmacy operations.

Allow cancellation and safe resumption of interrupted imports.

Never silently substitute missing data, delete existing records or overwrite manually maintained information.

Keep automatic future synchronization separately configurable from historical import preferences.

Apply these requirements to the universal accounting integration framework, including Tally, Marg, BUSY and future supported providers.

### PROMPT 10 — SUBSCRIPTIONS, PAYMENTS AND COMMERCIAL MODEL

Preserve the affordable freemium strategy.

Initial proposed pricing for validation:

- Free: ₹0.
- Plus: ₹149/month or ₹1,499/year.
- Pro: ₹299/month or ₹2,999/year.

Initial proposed limits:

- Free: 3 users, 5 devices.
- Plus: 6 users, 10 devices.
- Pro: 15 users, 25 devices.

Initially focus on one pharmacy branch per subscription, with multi-branch expansion considered separately.

Treat all prices and limits as proposals until owner approval and commercial validation.

#### Free plan

Preserve a genuinely useful free product:

- Core digital shortbook.
- Legitimate manual shortage entries.
- Basic search, voice and barcode functionality.
- Basic supplier grouping.
- WhatsApp and PDF sharing.
- Basic supported imports.
- Partial delivery tracking.
- Essential offline functionality.
- Basic returns and customer requests.
- Essential security.
- Basic backups and data export.
- Help Centre and support tickets.

#### Plus plan

Evaluate:

- Historical supplier rate comparison.
- Purchase scheme comparison.
- Advanced imports and reports.
- Advanced returns and credit notes.
- Customer management.
- Additional AI usage.
- Priority support.

#### Pro plan

Evaluate:

- Scheduled integrations.
- Advanced procurement intelligence.
- Inventory analytics.
- Reorder recommendations.
- Advanced AI capabilities.
- Verified bidirectional integrations.
- Greater automation.
- Assisted setup.

Never introduce:

- Advertisements.
- Essential security paywalls.
- Forced customer data lock-in.
- Unnecessary disruption to existing integrations.
- Loss of access to legitimate customer records after subscription expiry.

Design secure subscription enforcement, payment verification, refunds, invoices and graceful downgrade.

Evaluate actual infrastructure, support and AI costs before finalizing pricing.

### PROMPT 11 — SB MASTER COMPLETE BUSINESS CONTROL CENTRE

Expand SB Master into a secure operational management platform.

Include:

#### Shop Management Centre

- Registered pharmacies.
- Subscription management.
- Shop status.
- Authorized users.
- Account suspension and reactivation.
- Feature permissions.

#### Security Centre

- MFA status.
- Session and device management.
- Login attempts.
- Security alerts.
- Protected audit records.
- Emergency logout.
- Backup status.

#### Customer Support Centre

- Support tickets.
- Customer complaints.
- Human escalation.
- Ticket assignment and status.
- Resolution history.
- Feedback management.
- Common issue analysis.
- Support workload monitoring.

#### Integration Management Centre

- Supported accounting software.
- Verified compatibility.
- Connector versions.
- Synchronization health.
- Integration errors.
- Vendor deprecations.
- New integration requests.

#### AI Knowledge Centre

- Knowledge articles.
- Verified questions and answers.
- Customer feedback.
- Solution review and approval.
- AI accuracy evaluation.
- Provider configuration.
- AI usage and expenses.
- Privacy controls.

#### Technology Health Centre

- Server availability.
- Database health.
- Performance.
- Storage capacity.
- Backup status.
- Restore test status.
- Software dependency health.
- Unsupported technology warnings.
- Security vulnerabilities.
- Certificate expiry.
- API compatibility.
- Technical debt.
- Maintenance tasks.

#### Business Analytics

- Customer acquisition.
- Active pharmacies.
- Subscription revenue.
- Conversion rates.
- Customer retention.
- Operating costs.
- AI expenses.
- Support costs.
- Feature adoption.

Use measured data rather than fabricated statistics or health indicators.

Restrict administrative access according to least privilege.

#### Integration audits and onboarding

_Responsibilities from the integration audit and historical data requirements of 1 January 2027 (Prompt 9)_

- Show each pharmacy's connector version, category-wise health, data freshness and historical coverage.
- Receive support escalations with privacy-preserving diagnostics only.
- Control safe connector updates.

### PROMPT 12 — STOCKBOOK AI ECOSYSTEM

#### AI Support Assistant

Build an AI assistant accessible through the StockBook app and official website.

Support:

- StockBook feature explanations.
- Customer onboarding.
- Accounting integration setup.
- Tally and other connector troubleshooting.
- Backup troubleshooting.
- Error-code explanations.
- Subscription questions.
- Password reset guidance.
- App navigation assistance.
- Sanitized screenshot analysis.
- Authorized read-only diagnostics.
- Support ticket creation.
- Human escalation.

Support English, Hindi, Hinglish and Punjabi.

The assistant must identify itself as AI and acknowledge uncertainty when appropriate.

Do not provide medical diagnosis, prescriptions or treatment recommendations.

#### Proprietary knowledge base

Begin lightweight verified knowledge collection immediately, during ordinary development.

Collect:

- Product documentation.
- User guides.
- FAQs.
- Feature workflows.
- Common problems.
- Error codes.
- Troubleshooting procedures.
- Verified solutions.
- Integration instructions.
- Supported software versions.
- Release notes.
- Known limitations.
- Sanitized support resolutions.

Create structured knowledge records containing:

- Unique ID.
- Category.
- Question.
- Verified answer.
- Applicable versions.
- Language.
- Verification status.
- Last review date.
- Approval status.

Keep the knowledge base versioned, exportable and provider-independent.

Separate public documentation, approved AI knowledge, private customer support records and restricted internal technical documentation.

Do not expose confidential security information publicly.

#### RAG architecture

Use Retrieval-Augmented Generation initially.

Do not train a foundation LLM from scratch.

Build a provider-independent AI gateway capable of supporting:

- Gemini.
- GPT.
- Suitable open-weight models.
- Other future providers.

Select providers based on measured quality, privacy, availability and cost.

Keep AI replaceable without rewriting the application or losing proprietary knowledge.

#### Continuous improvement

Collect appropriate feedback with privacy safeguards.

Track:

- Whether a problem was resolved.
- Incorrect or unsupported answers.
- Unresolved queries.
- Human corrections.
- Common troubleshooting needs.

Require review before adding new trusted knowledge.

Do not automatically learn from unverified customer conversations.

Maintain a separate evaluation dataset.

Evaluate:

- Answer accuracy.
- Groundedness.
- Confirmed resolution rates.
- Hallucinations.
- Escalation quality.
- Response time.
- Cost per query.

#### AI security and privacy

- Enforce shop isolation.
- Restrict diagnostic tools.
- Prevent prompt injection and unauthorized tool use.
- Do not send unnecessary confidential data to external providers.
- Exclude passwords, private keys, API secrets and patient information.
- Implement retention, deletion and redaction.
- Review provider data processing and training policies.
- Do not allow uncontrolled production code or database modifications.
- Require authorization for consequential actions.
- Maintain human escalation.

#### AI cost sustainability

Use:

- Approved knowledge retrieval.
- Cached non-sensitive answers.
- Appropriate model routing.
- Usage limits.
- Spending limits.
- Cost monitoring.
- Graceful non-AI fallback.

Keep essential support accessible to every plan.

Evaluate optional AI document features, including notebook and invoice extraction.

Previously proposed allowances for validation:

- Free: 5 one-time notebook demo scans.
- Plus: 15 notebook scans monthly and 3 invoice demo scans.
- Pro: 50 notebook scans and 30 invoice scans monthly.

Validate actual accuracy, privacy and unit economics before finalizing allowances.

#### Future AI capabilities

After core support is reliable, evaluate:

- AI-assisted data mapping.
- AI procurement guidance.
- Inventory insights.
- Business report explanations.
- Technical diagnostics.
- Feedback analysis.
- Developer maintenance assistance.

Consider fine-tuning or private model hosting only when justified by measured performance, privacy or business requirements.

#### Guided integration troubleshooting

_Responsibilities from the integration audit and historical data requirements of 1 January 2027 (Prompt 9)_

- Explain integration errors and audit results in simple words and guide the owner step by step.
- Never delete, merge or write accounting data by itself; escalate to support when unsure.

### PROMPT 13 — OFFICIAL WEBSITE, CUSTOMER ACQUISITION AND SUPPORT

Create a dedicated professional StockBook website.

Include:

- Homepage.
- Product introduction.
- Feature pages.
- Pricing.
- Authorized downloads.
- Getting started guides.
- Help Centre.
- Searchable documentation.
- Tutorials.
- AI Support Assistant.
- Contact Us.
- Support ticket creation.
- Authenticated ticket tracking.
- Public system status.
- Release notes.
- Verified integration compatibility list.
- Request a new integration.
- Privacy Policy.
- Terms and Conditions.
- Refund and cancellation policy.

Use one authorized support infrastructure shared between the website, StockBook app and SB Master.

Do not expose private administrative functions or pharmacy data publicly.

The public website should remain available independently where practical, including during application outages.

Develop an affordable customer acquisition strategy:

- Pharmacy onboarding.
- Guided demonstrations.
- Referral opportunities.
- Pharmacy association outreach.
- Accounting vendor partnerships.
- Customer feedback.
- Genuine, consent-based testimonials.
- Educational content.
- Pilot pharmacies.

Do not fabricate reviews, customer numbers or savings claims.

#### Self-service onboarding pages

_Responsibilities from the integration audit and historical data requirements of 1 January 2027 (Prompt 9)_

- Connector download, pairing and history-selection guides, and a list of supported accounting software and versions.

### PROMPT 14 — COMPLETE QA, COMPATIBILITY AND PHARMACY PILOT

Perform risk-appropriate testing:

- Unit tests.
- Integration tests.
- API authorization tests.
- Tenant isolation tests.
- Frontend tests.
- End-to-end tests.
- Database migration tests.
- Offline synchronization tests.
- Backup and recovery tests.
- Security regression tests.
- Performance tests.
- Accessibility tests.
- Browser and device compatibility tests.
- Actual Android device testing.
- Actual Windows connector testing.
- Actual accounting software compatibility testing.
- Subscription and payment verification.
- AI accuracy and privacy testing.

Use realistic pharmacy workflows.

Verify existing data volumes and progressively larger synthetic workloads.

Complete a controlled pilot before broad commercial release.

Track:

- Time saved.
- Shortage reduction.
- Purchasing improvements.
- Customer satisfaction.
- Confirmed support resolution.
- Retention.
- Conversion.
- Actual operating costs.
- Reported bugs.

Collect early feedback from authorized pilot users when security and privacy prerequisites are satisfied.

Do not claim successful commercial readiness based solely on automated tests.

#### Integration audit tests

_Responsibilities from the integration audit and historical data requirements of 1 January 2027 (Prompt 9)_

- Regression tests made from the verified findings of the current Tally audit, on synthetic data.
- Compatibility tests per provider and version; overlapping periods, renamed companies, financial-year change, interrupted and repeated imports.

### PROMPT 15 — COMMERCIAL LAUNCH AND CONTINUOUS EVOLUTION

Prepare a controlled commercial launch.

Include:

- Final security and privacy review.
- Legal review.
- Production readiness assessment.
- Verified integration compatibility.
- Subscription pricing validation.
- Payment readiness.
- Support readiness.
- Website readiness.
- Backup and disaster recovery readiness.
- Customer onboarding.
- Monitoring and alerting.
- Incident response.
- Maintenance responsibilities.
- Business growth roadmap.

Establish a permanent modernization and sustainability framework.

---

## PART D — PERMANENT ENGINEERING STANDARDS

### 4. Architecture and technology sustainability

For every future prompt:

- Prefer modular and maintainable architecture.
- Use stable, supported technologies.
- Avoid unnecessary dependencies.
- Avoid premature microservices.
- Avoid unnecessary rewrites.
- Maintain versioned APIs and contracts.
- Document important architecture decisions.
- Preserve backward compatibility where reasonable.
- Establish deprecation and migration policies.
- Avoid unnecessary vendor lock-in.
- Maintain open-format customer data exports.
- Preserve affordable incremental scalability.
- Minimize resource and energy consumption.

Do not adopt new technology solely because it is new.

Prefer measurable customer and engineering benefits.

### 5. Continuous technical monitoring

Maintain:

- Dependency inventory.
- Software bill of materials.
- Vulnerability scanning.
- End-of-life technology detection.
- Dependency licensing checks.
- Deprecated API monitoring.
- Browser and operating system compatibility.
- Android compatibility.
- Accounting integration compatibility.
- SSL certificate expiry monitoring.
- Database health checks.
- Storage capacity monitoring.
- Error monitoring.
- Performance metrics.
- Technical debt tracking.
- Backup verification.

Use automation to detect issues and propose updates.

Never hide genuine warnings, suppress errors or disable tests to obtain green results.

Automatically proposed changes must still undergo appropriate testing and approval.

### 6. Permanent maintenance schedule

Daily:

- Service health.
- Critical errors.
- Backup status.
- Security alerts.

Weekly:

- Dependency scans.
- Vulnerability review.
- Outstanding incidents.

Monthly:

- Tested dependency updates.
- Performance review.
- Compatibility review.
- Cost review.

Quarterly:

- Technical debt review.
- Recovery exercises.
- Regression testing.
- Security review.

Every six months:

- Architecture review.
- Scalability assessment.
- Technology lifecycle assessment.

Yearly:

- Business continuity review.
- Privacy and legal review.
- Infrastructure evaluation.
- AI provider evaluation.
- Technology roadmap update.

Address critical vulnerabilities promptly rather than waiting for scheduled maintenance.

### 7. Controlled releases

Maintain an appropriate release workflow:

1. Development on an isolated branch.
2. Code review.
3. Automated tests.
4. Security verification.
5. Staging validation.
6. Migration and compatibility checks.
7. Appropriate backup preparation.
8. Explicit production approval.
9. Controlled release.
10. Post-release monitoring.

Keep critical fixes independently releasable where practical.

Do not automatically deploy unverified AI-generated code.

Use risk-appropriate verification rather than unnecessarily repeating lengthy procedures.

### 8. Business continuity and developer succession

StockBook must not depend entirely on the founder, one developer, one AI coding assistant or one hosting provider.

Maintain:

- Architecture documentation.
- Setup instructions.
- Development environment instructions.
- Deployment procedures.
- Database documentation.
- Integration specifications.
- Testing documentation.
- Recovery runbooks.
- Operational ownership records.
- Secure credential procedures.
- Release history.
- Source-code ownership and licensing records.
- Infrastructure migration procedures.

Document how future authorized developers can maintain the product.

Ensure the business can continue operating even when original technologies are replaced.

### 9. Financial sustainability

Track:

- Infrastructure cost per active pharmacy.
- AI cost per query.
- Storage costs.
- Backup costs.
- Integration maintenance costs.
- Payment processing costs.
- Customer acquisition costs.
- Support costs.
- Revenue and retention.

Prefer affordable infrastructure while maintaining necessary security and reliability.

Do not make free-tier availability a permanent architectural dependency.

Monitor actual quotas and billing.

Do not purchase paid services without owner approval.

---

## PART E — IMMEDIATE EXECUTION INSTRUCTIONS

For now:

1. Reconcile the actual Batch 4 release and production status.
2. Complete the currently approved security work.
3. Consolidate every requirement in this directive into the existing 15-prompt roadmap.
4. Update the progress tracker.
5. Create or update the permanent engineering standards document.
6. Establish a lightweight verified knowledge collection structure.
7. Identify overlapping requirements and consolidate them without duplication.
8. Preserve all previously completed work.
9. Identify any conflicting or superseded roadmap decisions.
10. Do not begin implementing unrelated AI, website, subscription or accounting integration features during the remaining security release work.

After Prompt 3 has been reviewed, proceed with Prompt 4 according to the updated roadmap.

Do not implement Prompts 4–15 simultaneously.

Work in manageable batches with measurable acceptance criteria.

Do not request repeated owner approvals for ordinary development decisions.

Require explicit approval for:

- Production deployments.
- Destructive data operations.
- Repository visibility changes.
- Paid services.
- Consequential infrastructure changes.
- Actual customer-data restoration into separate environments.
- Changes affecting existing customer commitments.

Do not expose confidential security documentation, private keys, credentials or customer information in public repositories.

---

## PART F — REQUIRED CONSOLIDATION REPORT

After reviewing this directive, provide:

1. Updated complete 15-prompt master roadmap.
2. Current actual production and development status.
3. Completed versus pending requirements.
4. All newly added requirements and their assigned prompts.
5. Remaining Prompt 3 blockers.
6. Immediate next action.
7. Permanent engineering standards.
8. AI and proprietary knowledge base roadmap.
9. Universal accounting integration roadmap.
10. Official website and customer support roadmap.
11. Commercial and subscription strategy.
12. Long-term maintenance framework.
13. Known technical limitations.
14. Future cost categories.
15. Owner-required decisions.

Clearly distinguish:

- Planned.
- Implemented.
- Tested.
- Deployed.
- Production-verified.
- Blocked.

Do not claim that documentation updates mean features are implemented.

Do not claim complete security, universal compatibility, guaranteed profitability or 100-year maintenance-free operation.

Explain the consolidation report and owner-required actions in simple Hinglish.

Preserve this directive as the long-term source of truth for future StockBook development.

Our objective is not merely to build more features. It is to build a secure, useful, affordable and continuously evolving software business that delivers measurable value to pharmacists.
