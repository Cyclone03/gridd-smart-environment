import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles/global.css";
import "./styles/features.css";
import { initializeCsrf } from "./requests/csrf";

async function bootstrap() {
  try {
    await initializeCsrf();

    createRoot(document.getElementById("root")!).render(
      <StrictMode>
        <App />
      </StrictMode>,
    );
  } catch (error) {
    console.error("Erreur d'initialisation CSRF :", error);
  }
}

bootstrap();