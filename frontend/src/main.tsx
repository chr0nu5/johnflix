import { MotionConfig } from "motion/react";
import "@fontsource-variable/manrope";
import "@fontsource-variable/bodoni-moda";
import "@fontsource-variable/bodoni-moda/wght-italic.css";
import "./styles/tokens.css";
import "./styles/cinema.css";
import "./styles/release.css";
import "./i18n";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import { ConfigProvider } from "./lib/config";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 60 * 1000,
      refetchOnWindowFocus: false,
    },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ConfigProvider>
        <MotionConfig reducedMotion="user">
          <App />
        </MotionConfig>
      </ConfigProvider>
    </QueryClientProvider>
  </StrictMode>,
);
