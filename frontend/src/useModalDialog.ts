import {useLayoutEffect,type RefObject} from 'react';

type FocusOptions = {
 opener?: HTMLElement | null;
 fallback?: RefObject<HTMLElement | null>;
};

/** Close the captured native node before React detaches its top-layer owner. */
export function useModalDialog(ref: RefObject<HTMLDialogElement | null>, focus?: FocusOptions) {
 useLayoutEffect(() => {
  const node = ref.current;
  const active = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const opener = focus?.opener ?? active;
  node?.showModal();
  return () => {
   node?.close();
   const remaining = [...document.querySelectorAll<HTMLDialogElement>('dialog[open]')];
   const parent = opener?.closest<HTMLDialogElement>('dialog[open]') ??
    (remaining.length === 1 ? remaining[0] : null);
   if (opener?.isConnected && opener !== document.body && (!remaining.length || parent?.contains(opener)) &&
       !opener.matches(':disabled') && !opener.closest('[hidden],[inert]')) {
    opener.focus({preventScroll:true});
   }
   if (parent && !parent.contains(document.activeElement)) {
    parent.focus({preventScroll:true});
   } else if (!remaining.length && (!document.activeElement || document.activeElement === document.body)) {
    focus?.fallback?.current?.focus({preventScroll:true});
   }
  };
 }, []);
}
