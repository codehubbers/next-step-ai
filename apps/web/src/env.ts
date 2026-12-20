import { createEnv } from "@t3-oss/env-nextjs";
import * as z from "zod";

export const env = createEnv({
  server: {
    // Server env goes here
    NODE_ENV: z.enum(["development", "production", "test"]),
  },
  client: {
    // Public env goes here
  },
  // If you're using Next.js < 13.4.4, you'll need to specify the runtimeEnv manually
  runtimeEnv: {
    // Destruct env here
    NODE_ENV: process.env.NODE_ENV,
  },
});
