import { createContext, useContext } from 'react';

/** Lets any page open the ⌘K command bar. */
export const CommandBarContext = createContext<{ open: () => void }>({ open: () => undefined });
export const useCommandBar = () => useContext(CommandBarContext);
