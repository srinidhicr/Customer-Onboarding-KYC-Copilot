# KYC-001: Customer Identification Policy

## §1.1 Purpose
This policy defines the minimum identification requirements for onboarding a new
retail or business customer at the bank. It applies to all synthetic onboarding
cases processed by the Customer Onboarding & KYC Copilot.

## §1.2 Accepted Identity Documents
A customer must supply exactly one primary identity document from the following
list:
- Passport (machine-readable, government-issued)
- National identity card
- Driver's license (only where it includes a photograph and government issuer)

A primary identity document must show: full legal name, date of birth, document
number, issuing authority, and expiry date (where applicable).

## §1.3 Proof of Address
A customer must supply one proof-of-address document dated within the last 3
months from the case submission date. Accepted types: utility bill, bank
statement, government tax correspondence, or signed tenancy agreement.

## §1.4 Name Matching
The name on the primary identity document and the proof-of-address document must
match the name supplied in the onboarding case. Minor formatting differences
(middle initials, honorifics) are acceptable; substantive mismatches must be
escalated to Enhanced Due Diligence (see KYC-006 §6.3).

## §1.5 Masking of Sensitive Fields
Document numbers and dates of birth are sensitive fields. They must never be
displayed or logged in unmasked plaintext at any stage of processing. See
Security Policy (guardrails module) for the masking implementation.
