/**
 * Action Executor
 * ===============
 * Translates Action objects from the backend into actual browser interactions
 * on a target iframe or the page itself.
 *
 * For the iframe-based approach, we simulate actions by dispatching DOM events
 * at the correct coordinates within the iframe. For security reasons, we use
 * postMessage to communicate with an embedded page when cross-origin.
 *
 * The executor also provides a visual cursor overlay to show the user what's
 * happening.
 */

import type { Action, Coordinates } from './types';

export interface ExecutionResult {
  success: boolean;
  error?: string;
}

/**
 * Execute an action on the target element (iframe contentWindow or document).
 * Returns after the action completes (including any waits).
 */
export async function executeAction(
  action: Action,
  iframeEl: HTMLIFrameElement | null
): Promise<ExecutionResult> {
  try {
    switch (action.type) {
      case 'click':
        return await performClick(action.coordinates!, iframeEl);
      case 'double_click':
        return await performDoubleClick(action.coordinates!, iframeEl);
      case 'right_click':
        return await performRightClick(action.coordinates!, iframeEl);
      case 'type':
        return await performType(action.text ?? '', iframeEl);
      case 'key':
        return await performKey(action.text ?? '', iframeEl);
      case 'scroll':
        return await performScroll(
          action.direction ?? 'down',
          action.amount ?? 300,
          action.coordinates,
          iframeEl
        );
      case 'hover':
        return await performHover(action.coordinates!, iframeEl);
      case 'drag':
        return await performDrag(action.coordinates!, action.drag_to!, iframeEl);
      case 'wait':
        await sleep(action.duration_ms ?? 1000);
        return { success: true };
      case 'done':
        return { success: true };
      case 'fail':
        return { success: false, error: action.description };
      default:
        return { success: false, error: `Unknown action type: ${action.type}` };
    }
  } catch (err: any) {
    return { success: false, error: err.message ?? String(err) };
  }
}

// ---------------------------------------------------------------------------
// Individual action implementations — use postMessage to the iframe
// ---------------------------------------------------------------------------

function sendToIframe(
  iframe: HTMLIFrameElement | null,
  message: Record<string, unknown>
): void {
  if (iframe?.contentWindow) {
    iframe.contentWindow.postMessage(
      { source: 'ui-navigator', ...message },
      '*'
    );
  }
}

async function performClick(
  coords: Coordinates,
  iframe: HTMLIFrameElement | null
): Promise<ExecutionResult> {
  sendToIframe(iframe, {
    action: 'click',
    x: coords.x,
    y: coords.y,
  });
  await sleep(100);
  return { success: true };
}

async function performDoubleClick(
  coords: Coordinates,
  iframe: HTMLIFrameElement | null
): Promise<ExecutionResult> {
  sendToIframe(iframe, {
    action: 'dblclick',
    x: coords.x,
    y: coords.y,
  });
  await sleep(100);
  return { success: true };
}

async function performRightClick(
  coords: Coordinates,
  iframe: HTMLIFrameElement | null
): Promise<ExecutionResult> {
  sendToIframe(iframe, {
    action: 'contextmenu',
    x: coords.x,
    y: coords.y,
  });
  await sleep(100);
  return { success: true };
}

async function performType(
  text: string,
  iframe: HTMLIFrameElement | null
): Promise<ExecutionResult> {
  sendToIframe(iframe, {
    action: 'type',
    text,
  });
  await sleep(text.length * 30 + 100);
  return { success: true };
}

async function performKey(
  key: string,
  iframe: HTMLIFrameElement | null
): Promise<ExecutionResult> {
  sendToIframe(iframe, {
    action: 'key',
    key,
  });
  await sleep(100);
  return { success: true };
}

async function performScroll(
  direction: string,
  amount: number,
  coords: Coordinates | null | undefined,
  iframe: HTMLIFrameElement | null
): Promise<ExecutionResult> {
  sendToIframe(iframe, {
    action: 'scroll',
    direction,
    amount,
    x: coords?.x ?? 0,
    y: coords?.y ?? 0,
  });
  await sleep(300);
  return { success: true };
}

async function performHover(
  coords: Coordinates,
  iframe: HTMLIFrameElement | null
): Promise<ExecutionResult> {
  sendToIframe(iframe, {
    action: 'hover',
    x: coords.x,
    y: coords.y,
  });
  await sleep(100);
  return { success: true };
}

async function performDrag(
  from: Coordinates,
  to: Coordinates,
  iframe: HTMLIFrameElement | null
): Promise<ExecutionResult> {
  sendToIframe(iframe, {
    action: 'drag',
    fromX: from.x,
    fromY: from.y,
    toX: to.x,
    toY: to.y,
  });
  await sleep(500);
  return { success: true };
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// ---------------------------------------------------------------------------
// Screenshot capture utility
// ---------------------------------------------------------------------------

/**
 * Capture the iframe content as a base64 PNG screenshot.
 * Uses html2canvas-style approach or canvas drawImage for same-origin iframes.
 * For cross-origin, we rely on the injected script sending us screenshots.
 */
export function captureIframeScreenshot(
  iframe: HTMLIFrameElement
): Promise<string> {
  return new Promise((resolve, reject) => {
    try {
      // For same-origin iframes, try direct canvas capture
      const canvas = document.createElement('canvas');
      canvas.width = iframe.clientWidth;
      canvas.height = iframe.clientHeight;
      const ctx = canvas.getContext('2d')!;

      // Try drawing the iframe via a foreign object
      // This works for same-origin content
      const svgData = `
        <svg xmlns="http://www.w3.org/2000/svg" width="${canvas.width}" height="${canvas.height}">
          <foreignObject width="100%" height="100%">
            <div xmlns="http://www.w3.org/1999/xhtml">
              ${iframe.contentDocument?.documentElement.outerHTML ?? ''}
            </div>
          </foreignObject>
        </svg>`;

      const img = new Image();
      img.onload = () => {
        ctx.drawImage(img, 0, 0);
        resolve(canvas.toDataURL('image/png'));
      };
      img.onerror = () => {
        // Fallback: request screenshot from injected script
        requestScreenshotViaPostMessage(iframe, resolve, reject);
      };
      img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svgData)}`;
    } catch {
      // Cross-origin fallback
      requestScreenshotViaPostMessage(iframe, resolve, reject);
    }
  });
}

function requestScreenshotViaPostMessage(
  iframe: HTMLIFrameElement,
  resolve: (value: string) => void,
  reject: (reason: Error) => void
): void {
  const timeout = setTimeout(
    () => reject(new Error('Screenshot capture timed out')),
    5000
  );

  const handler = (event: MessageEvent) => {
    if (event.data?.source === 'ui-navigator' && event.data?.type === 'screenshot') {
      clearTimeout(timeout);
      window.removeEventListener('message', handler);
      resolve(event.data.screenshot);
    }
  };

  window.addEventListener('message', handler);
  iframe.contentWindow?.postMessage(
    { source: 'ui-navigator', action: 'capture-screenshot' },
    '*'
  );
}
