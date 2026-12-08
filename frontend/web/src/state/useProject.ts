import { useEffect } from "react";
import { useParams } from "react-router-dom";
import { useProjects } from "./projects";

/** The project named in the route (/p/:repoId/...), remembered as the last open project. */
export function useRouteProject() {
  const { repoId } = useParams();
  const { get, loaded, remember } = useProjects();
  const project = get(repoId);
  useEffect(() => { if (project) remember(project.repo_id); }, [project, remember]);
  return { repoId: repoId ?? "", project, loaded };
}
