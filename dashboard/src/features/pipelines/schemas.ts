import { z } from "zod";

export const ConnectRepositorySchema = z.object({
  repositoryUrl: z
    .string()
    .trim()
    .min(1, "Enter a repository URL to connect.")
    .max(500, "Repository URLs can be up to 500 characters.")
    .refine((val) => {
      try {
        const u = new URL(val);
        return (u.protocol === "https:" || u.protocol === "http:") &&
          !u.username && !u.password && !u.search && !u.hash;
      } catch {
        return false;
      }
    }, "Enter an HTTP(S) repository URL without credentials, a query, or a fragment."),
  pipelineId: z
    .string()
    .trim()
    .min(3, "Pipeline ID must be 3 to 48 characters using lowercase letters, digits, and hyphens.")
    .max(48, "Pipeline ID must be 3 to 48 characters using lowercase letters, digits, and hyphens.")
    .regex(
      /^[a-z0-9][a-z0-9-]*[a-z0-9]$/,
      "Use lowercase letters, digits, and hyphens only (cannot start or end with a hyphen)."
    ),
  branch: z
    .string()
    .trim()
    .min(1, "Enter a branch name such as main.")
    .max(255, "Branch names can be up to 255 characters.")
    .refine((v) => !/\s/.test(v), "Branch names cannot contain spaces.")
    .refine((v) => !v.includes(".."), "Branch names cannot contain '..'."),
});

export type ConnectRepositoryValues = z.infer<typeof ConnectRepositorySchema>;
