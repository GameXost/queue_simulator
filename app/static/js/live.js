(() => {
  const region = document.querySelector("[data-queue-live]");
  if (!region) return;

  const fragmentUrl = region.dataset.fragmentUrl;
  const websocketUrl = new URL(region.dataset.websocketUrl, window.location.href);
  websocketUrl.protocol = window.location.protocol === "https:" ? "wss:" : "ws:";

  const minDelay = 1000;
  const maxDelay = 15000;
  let reconnectDelay = minDelay;
  let refreshPending = false;
  let refreshing = false;

  function replaceFragment(html) {
    const input = region.querySelector('input[name="work_title"]');
    const focused = input && input === document.activeElement;
    region.innerHTML = html;

    const newInput = region.querySelector('input[name="work_title"]');
    if (input && newInput) {
      newInput.value = input.value;
      if (focused) {
        newInput.focus({preventScroll: true});
        newInput.setSelectionRange(input.selectionStart, input.selectionEnd);
      }
    }
  }

  async function refresh() {
    refreshPending = true;
    if (refreshing) return;

    refreshing = true;
    let retryDelay = minDelay;
    while (refreshPending) {
      refreshPending = false;
      try {
        const response = await fetch(fragmentUrl, {
          cache: "no-store",
          redirect: "error",
          signal: AbortSignal.timeout(10000),
        });
        if (!response.ok) throw new Error("Не удалось загрузить очередь");
        replaceFragment(await response.text());
        retryDelay = minDelay;
      } catch {
        refreshPending = true;
        await new Promise((resolve) => window.setTimeout(resolve, retryDelay));
        retryDelay = Math.min(retryDelay * 2, maxDelay);
      }
    }
    refreshing = false;
  }

  function connect() {
    const socket = new WebSocket(websocketUrl);
    socket.addEventListener("open", () => {
      reconnectDelay = minDelay;
      refresh();
    });
    socket.addEventListener("message", (event) => {
      if (event.data === "changed") refresh();
    });
    socket.addEventListener("close", () => {
      window.setTimeout(connect, reconnectDelay);
      reconnectDelay = Math.min(reconnectDelay * 2, maxDelay);
    });
  }

  connect();
})();
