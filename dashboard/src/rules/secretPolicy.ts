export interface SecretPatternRule {
  id: string;
  name: string;
  pattern: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM";
  action: "BLOCK";
  description: string;
}

/** Mirrored from security/secrets/severity.py */
export const SECRET_PATTERN_RULES: readonly SecretPatternRule[] = [
  {
    id: "private-key",
    name: "Private RSA / PEM / SSH Key",
    pattern: "-----BEGIN (?:RSA |OPENSSH )?PRIVATE KEY-----",
    severity: "CRITICAL",
    action: "BLOCK",
    description: "Private cryptographic key committed or echoed in workflow logs.",
  },
  {
    id: "aws-access-token",
    name: "AWS Access Key ID",
    pattern: "AKIA[0-9A-Z]{16}",
    severity: "HIGH",
    action: "BLOCK",
    description: "Amazon Web Services long-lived IAM access token.",
  },
  {
    id: "github-pat",
    name: "GitHub Personal Access Token",
    pattern: "ghp_[0-9a-zA-Z]{36}",
    severity: "HIGH",
    action: "BLOCK",
    description: "GitHub classic or fine-grained personal access token.",
  },
  {
    id: "stripe-access-token",
    name: "Stripe Live Secret Key",
    pattern: "sk_live_[0-9a-zA-Z]{24,}",
    severity: "HIGH",
    action: "BLOCK",
    description: "Stripe payment secret key in pipeline source or config.",
  },
  {
    id: "generic-api-key",
    name: "High-Entropy Generic API Credential",
    pattern: "(api_key|password|secret)\\s*=\\s*<entropy >= 4.5>",
    severity: "HIGH",
    action: "BLOCK",
    description: "Plain assignment containing high-entropy key material.",
  },
];
