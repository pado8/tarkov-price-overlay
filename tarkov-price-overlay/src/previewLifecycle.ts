// Serialize native creation and destruction across rapid close/reopen and React StrictMode.
// Creation only builds hidden windows. The caller checks cancellation before showing them.
export function createPreviewLifecycle(invoke: (command: "prepare_previews" | "destroy_previews") => Promise<void>) {
  let queue = Promise.resolve();
  let ready = Promise.resolve(false);
  return {
    ready: () => ready,
    open() {
      let active = true;
      queue = queue.then(async () => {
        if (active) await invoke("prepare_previews");
      });
      ready = queue.then(() => active, (error) => {
        console.warn("Capture preview unavailable", error);
        return false;
      });
      return () => {
        active = false;
        ready = Promise.resolve(false);
        queue = queue.catch(() => {}).then(() => invoke("destroy_previews")).catch(console.warn);
      };
    },
  };
}
