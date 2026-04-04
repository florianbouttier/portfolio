import { createRoot } from "react-dom/client";
import App from "./App";
import "katex/dist/katex.min.css";
import "./styles.css";

document.documentElement.classList.add("dark");
document.body.classList.add("dark");

createRoot(document.getElementById("root")!).render(<App />);
