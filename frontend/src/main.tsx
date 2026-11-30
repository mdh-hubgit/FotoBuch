import React from "react";
import ReactDOM from "react-dom/client";

function App() {
  return <div style={{ padding: 24, fontFamily: "system-ui" }}>Fotobuch Studio</div>;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
