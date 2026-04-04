import { createRoot } from "react-dom/client";
import App from "./App";
import "katex/dist/katex.min.css";
import "./styles.css";

const storedTheme = window.localStorage.getItem("alpharank-theme");
const initialTheme =
  storedTheme === "light" || storedTheme === "dark"
    ? storedTheme
    : window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
const isDark = initialTheme === "dark";
document.documentElement.classList.toggle("dark", isDark);
document.body.classList.toggle("dark", isDark);

createRoot(document.getElementById("root")!).render(<App />);
