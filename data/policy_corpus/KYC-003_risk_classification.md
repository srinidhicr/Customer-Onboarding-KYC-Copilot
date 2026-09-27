# KYC-003: Customer Risk Classification

## §3.1 Risk Rating Levels
Every onboarded customer receives exactly one risk rating: LOW, MEDIUM, HIGH, or
UNKNOWN (UNKNOWN applies only when risk screening could not be completed, e.g.
due to a tool failure).

## §3.2 Baseline Risk Factors
The following factors contribute to a customer's baseline risk rating:
- Country of residence or nationality flagged as higher-risk jurisdiction
- Occupation category (e.g. cash-intensive businesses, government officials)
- Product type requested (e.g. correspondent banking is higher risk than a
  basic savings account)
- Source-of-funds complexity

## §3.3 Automatic HIGH Classification
A customer is automatically classified HIGH risk, overriding any baseline
calculation, if either of the following is true:
- A Politically Exposed Person (PEP) match is found (see KYC-004)
- A sanctions list match is found (see KYC-005)

## §3.4 Risk Factor Disclosure
The Risk Screening Agent must return the specific factors that drove the rating
(e.g. "PEP match: Synthetic Person A", "high-risk jurisdiction: XYZ") alongside
the numeric or categorical rating itself. A risk rating with no supporting
factors is incomplete evidence under the Citation-Resolves rule.
