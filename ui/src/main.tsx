import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles/global.css";
import "./styles/features.css";
import { initializeCsrf } from "./requests/csrf";

async function bootstrap() {
  try {
    await initializeCsrf();
  } catch (error) {
    // L'interface reste utilisable en lecture même si l'API ne répond pas :
    // le jeton sera de toute façon renvoyé par /api/alarm-admin/session/.
    console.error("Erreur d'initialisation CSRF :", error);
  }

  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}

void bootstrap();
