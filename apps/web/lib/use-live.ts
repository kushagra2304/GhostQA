"use client";

// Live run events over the API's WebSocket (/runs/{id}/live), with reconnect.
// The server first replays recent events, then streams new ones, and closes the
// socket after the run finishes.

import { useEffect, useRef, useState } from "react";
import { liveUrl, type LiveEvent, type RunStatus } from "./api";

export type LiveStep = Extract<LiveEvent, { type: "step" }>;
export type LiveFinding = Extract<LiveEvent, { type: "finding" }>;

const FINISHED: RunStatus[] = ["done", "failed", "stopped"];

export function useLive(runId: string, enabled: boolean) {
  const [steps, setSteps] = useState<LiveStep[]>([]);
  const [findings, setFindings] = useState<LiveFinding[]>([]);
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [connected, setConnected] = useState(false);
  const finished = useRef(false);

  useEffect(() => {
    if (!enabled) return;
    let socket: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;
    let cancelled = false;

    const connect = () => {
      socket = new WebSocket(liveUrl(runId));
      socket.onopen = () => {
        attempts = 0;
        setConnected(true);
      };
      socket.onmessage = (msg) => {
        const event = JSON.parse(msg.data) as LiveEvent;
        if (event.type === "step") {
          setSteps((prev) => (prev.some((s) => s.index === event.index) ? prev : [...prev, event]));
        } else if (event.type === "finding") {
          setFindings((prev) =>
            prev.some((f) => f.title === event.title && f.step === event.step) ? prev : [...prev, event],
          );
        } else if (event.type === "status") {
          setStatus(event.status);
          if (FINISHED.includes(event.status)) finished.current = true;
        }
      };
      socket.onclose = () => {
        setConnected(false);
        if (cancelled || finished.current || attempts >= 10) return;
        attempts += 1;
        retry = setTimeout(connect, Math.min(1000 * attempts, 5000)); // the API restarted, or the network blinked
      };
    };
    connect();
    return () => {
      cancelled = true;
      clearTimeout(retry);
      socket?.close();
    };
  }, [runId, enabled]);

  return { steps, findings, status, connected };
}

/** "Click "Add to cart"", "Type "abc" into "Email"", "Go to /products"… */
export function describeAction(step: { action: LiveStep["action"]; element: string | null }): string {
  const a = step.action;
  const name = step.element?.match(/"(.*?)"/)?.[1];
  switch (a.action) {
    case "click":
      return `Click ${name ? `"${name}"` : "an element"}`;
    case "type":
      return `Type "${a.text ?? ""}"${name ? ` into "${name}"` : ""}`;
    case "select":
      return `Choose "${a.text}"${name ? ` in "${name}"` : ""}`;
    case "press":
      return `Press ${a.text}`;
    case "navigate":
      return `Go to ${a.url}`;
    case "scroll":
      return `Scroll ${a.text ?? "down"}`;
    case "back":
      return "Go back";
    case "done":
      return "Finish exploring";
    default:
      return a.action;
  }
}
