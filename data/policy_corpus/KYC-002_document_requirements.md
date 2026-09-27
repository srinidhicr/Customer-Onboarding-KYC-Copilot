# KYC-002: Document Verification Requirements

## §2.1 Passport Validity
A passport is considered PASS only if its status field is "valid" and its expiry
date is after the case submission date. A passport with status "expired",
"damaged", or "unreadable" is a FAIL and requires the customer to resubmit.

## §2.2 Address Proof Recency
An address proof document is considered PASS only if it is dated within 90 days
of the case submission date. Address proofs older than 90 days are FAIL and must
be requested again.

## §2.3 Address Proof Type Validation
Only the document types listed in KYC-001 §1.3 are acceptable proof of address.
A document type not on that list (for example, a personal letter or an
unofficial statement) is FAIL regardless of its stated status.

## §2.4 Missing Documents
If a required document type (primary identity or proof of address) is absent
from the case entirely, the document verification result for that case is FAIL,
and the overall onboarding decision must be REQUEST_MORE (see KYC-007 §7.2).
Missing documents are never treated as an implicit PASS.

## §2.5 Document Check Citation Requirement
Every individual document check performed by the Document Verification Agent
must cite the specific policy section it was evaluated against (e.g. "KYC-002
§2.1"). A check with no citation is considered incomplete evidence.
