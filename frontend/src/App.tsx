import { useEffect, useState } from "react";
import Editor from "./components/Editor";
import ProjectList from "./components/ProjectList";

type Route = { view: "list" } | { view: "editor"; id: string };

function routeFromHash(): Route {
  const match = /^#\/project\/(.+)$/.exec(window.location.hash);
  if (match) return { view: "editor", id: decodeURIComponent(match[1]) };
  return { view: "list" };
}

export default function App() {
  const [route, setRoute] = useState<Route>(routeFromHash);

  useEffect(() => {
    const onHashChange = () => setRoute(routeFromHash());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    document.title =
      route.view === "editor" ? "Fotobuch Studio – Editor" : "Fotobuch Studio";
  }, [route]);

  const openProject = (id: string) => {
    window.location.hash = `/project/${encodeURIComponent(id)}`;
    setRoute({ view: "editor", id });
  };

  const closeProject = () => {
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
    setRoute({ view: "list" });
  };

  if (route.view === "editor") {
    return <Editor key={route.id} projectId={route.id} onBack={closeProject} />;
  }

  return <ProjectList onOpen={openProject} />;
}
