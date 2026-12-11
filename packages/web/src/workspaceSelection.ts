import { createContext, useContext } from "react";

export type WorkspaceSelection = {
  ref: string | null;
  net: string | null;
};

export type WorkspaceSelectionState = {
  selection: WorkspaceSelection;
  selectComponent: (ref: string | null) => void;
  selectNet: (net: string | null) => void;
  clearSelection: () => void;
};

export const WorkspaceSelectionContext = createContext<WorkspaceSelectionState>({
  selection: { ref: null, net: null },
  selectComponent: () => {},
  selectNet: () => {},
  clearSelection: () => {},
});

export function useWorkspaceSelection(): WorkspaceSelectionState {
  return useContext(WorkspaceSelectionContext);
}
