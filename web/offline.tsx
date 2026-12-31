import { createRoot } from "react-dom/client";
import Dashboard from "./app/dashboard";
const data = JSON.parse(document.getElementById("records")!.textContent!);
createRoot(document.getElementById("app")!).render(
  <Dashboard records={data} />,
);
