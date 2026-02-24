/**
 * Content script injected into the target page (iframe).
 * Listens for postMessage commands from the parent UI Navigator frame
 * and executes browser-level actions (clicks, typing, scrolling, etc.)
 *
 * This script should be served at /content-script.js and loaded into the
 * target page via a browser extension or proxy injection.
 *
 * For the same-origin iframe demo, we inject it directly.
 */

(function () {
  'use strict';

  const SOURCE_ID = 'ui-navigator';

  // Listen for commands from parent
  window.addEventListener('message', (event) => {
    const data = event.data;
    if (!data || data.source !== SOURCE_ID) return;

    switch (data.action) {
      case 'click':
        simulateClick(data.x, data.y);
        break;
      case 'dblclick':
        simulateDblClick(data.x, data.y);
        break;
      case 'contextmenu':
        simulateContextMenu(data.x, data.y);
        break;
      case 'type':
        simulateTyping(data.text);
        break;
      case 'key':
        simulateKeyPress(data.key);
        break;
      case 'scroll':
        simulateScroll(data.direction, data.amount, data.x, data.y);
        break;
      case 'hover':
        simulateHover(data.x, data.y);
        break;
      case 'drag':
        simulateDrag(data.fromX, data.fromY, data.toX, data.toY);
        break;
      case 'capture-screenshot':
        captureAndSendScreenshot();
        break;
    }
  });

  function getElementAtPoint(x, y) {
    return document.elementFromPoint(x, y);
  }

  function simulateClick(x, y) {
    const el = getElementAtPoint(x, y);
    if (!el) return;

    // Move focus, dispatch events
    const events = ['mousedown', 'mouseup', 'click'];
    for (const type of events) {
      el.dispatchEvent(
        new MouseEvent(type, {
          bubbles: true,
          cancelable: true,
          clientX: x,
          clientY: y,
          button: 0,
        })
      );
    }

    // Also try native click for links/buttons
    if (el.click) el.click();
    if (el.focus) el.focus();
  }

  function simulateDblClick(x, y) {
    const el = getElementAtPoint(x, y);
    if (!el) return;

    el.dispatchEvent(
      new MouseEvent('dblclick', {
        bubbles: true,
        cancelable: true,
        clientX: x,
        clientY: y,
      })
    );
  }

  function simulateContextMenu(x, y) {
    const el = getElementAtPoint(x, y);
    if (!el) return;

    el.dispatchEvent(
      new MouseEvent('contextmenu', {
        bubbles: true,
        cancelable: true,
        clientX: x,
        clientY: y,
        button: 2,
      })
    );
  }

  function simulateTyping(text) {
    const activeEl = document.activeElement;
    if (!activeEl) return;

    // For input/textarea elements, set value directly
    if (activeEl.tagName === 'INPUT' || activeEl.tagName === 'TEXTAREA') {
      // Use native input setter to trigger React/framework change handlers
      const nativeInputValueSetter = Object.getOwnPropertyDescriptor(
        window.HTMLInputElement.prototype,
        'value'
      )?.set;
      const nativeTextareaValueSetter = Object.getOwnPropertyDescriptor(
        window.HTMLTextAreaElement.prototype,
        'value'
      )?.set;

      const setter =
        activeEl.tagName === 'TEXTAREA'
          ? nativeTextareaValueSetter
          : nativeInputValueSetter;

      if (setter) {
        setter.call(activeEl, activeEl.value + text);
      } else {
        activeEl.value += text;
      }

      // Fire input event
      activeEl.dispatchEvent(new Event('input', { bubbles: true }));
      activeEl.dispatchEvent(new Event('change', { bubbles: true }));
    } else if (activeEl.isContentEditable) {
      document.execCommand('insertText', false, text);
    }

    // Also dispatch keydown/keyup for each character
    for (const char of text) {
      activeEl.dispatchEvent(
        new KeyboardEvent('keydown', {
          key: char,
          bubbles: true,
          cancelable: true,
        })
      );
      activeEl.dispatchEvent(
        new KeyboardEvent('keypress', {
          key: char,
          bubbles: true,
          cancelable: true,
        })
      );
      activeEl.dispatchEvent(
        new KeyboardEvent('keyup', {
          key: char,
          bubbles: true,
          cancelable: true,
        })
      );
    }
  }

  function simulateKeyPress(keyCombo) {
    const activeEl = document.activeElement || document.body;

    // Parse combo like "Ctrl+A" or "Enter"
    const parts = keyCombo.split('+');
    const key = parts[parts.length - 1];
    const ctrlKey = parts.includes('Ctrl') || parts.includes('Control');
    const shiftKey = parts.includes('Shift');
    const altKey = parts.includes('Alt');
    const metaKey = parts.includes('Meta') || parts.includes('Cmd');

    const opts = {
      key: key,
      code: getKeyCode(key),
      bubbles: true,
      cancelable: true,
      ctrlKey,
      shiftKey,
      altKey,
      metaKey,
    };

    activeEl.dispatchEvent(new KeyboardEvent('keydown', opts));
    activeEl.dispatchEvent(new KeyboardEvent('keypress', opts));
    activeEl.dispatchEvent(new KeyboardEvent('keyup', opts));

    // Handle Enter on forms
    if (key === 'Enter' && activeEl.form) {
      activeEl.form.dispatchEvent(
        new Event('submit', { bubbles: true, cancelable: true })
      );
    }
  }

  function getKeyCode(key) {
    const map = {
      Enter: 'Enter',
      Tab: 'Tab',
      Escape: 'Escape',
      Backspace: 'Backspace',
      Delete: 'Delete',
      ArrowUp: 'ArrowUp',
      ArrowDown: 'ArrowDown',
      ArrowLeft: 'ArrowLeft',
      ArrowRight: 'ArrowRight',
      Home: 'Home',
      End: 'End',
      PageUp: 'PageUp',
      PageDown: 'PageDown',
      Space: 'Space',
    };
    return map[key] || `Key${key.toUpperCase()}`;
  }

  function simulateScroll(direction, amount, x, y) {
    const el = getElementAtPoint(x, y) || document.documentElement;
    const scrollEl = findScrollableParent(el);

    const scrollOpts = { behavior: 'smooth' };

    switch (direction) {
      case 'up':
        scrollEl.scrollBy({ top: -amount, ...scrollOpts });
        break;
      case 'down':
        scrollEl.scrollBy({ top: amount, ...scrollOpts });
        break;
      case 'left':
        scrollEl.scrollBy({ left: -amount, ...scrollOpts });
        break;
      case 'right':
        scrollEl.scrollBy({ left: amount, ...scrollOpts });
        break;
    }
  }

  function findScrollableParent(el) {
    let current = el;
    while (current && current !== document.documentElement) {
      const style = window.getComputedStyle(current);
      if (
        style.overflow === 'auto' ||
        style.overflow === 'scroll' ||
        style.overflowY === 'auto' ||
        style.overflowY === 'scroll'
      ) {
        return current;
      }
      current = current.parentElement;
    }
    return document.documentElement;
  }

  function simulateHover(x, y) {
    const el = getElementAtPoint(x, y);
    if (!el) return;

    el.dispatchEvent(
      new MouseEvent('mouseover', {
        bubbles: true,
        clientX: x,
        clientY: y,
      })
    );
    el.dispatchEvent(
      new MouseEvent('mousemove', {
        bubbles: true,
        clientX: x,
        clientY: y,
      })
    );
  }

  function simulateDrag(fromX, fromY, toX, toY) {
    const el = getElementAtPoint(fromX, fromY);
    if (!el) return;

    el.dispatchEvent(
      new MouseEvent('mousedown', {
        bubbles: true,
        clientX: fromX,
        clientY: fromY,
      })
    );

    // Simulate intermediate moves
    const steps = 10;
    for (let i = 0; i <= steps; i++) {
      const x = fromX + ((toX - fromX) * i) / steps;
      const y = fromY + ((toY - fromY) * i) / steps;
      el.dispatchEvent(
        new MouseEvent('mousemove', {
          bubbles: true,
          clientX: x,
          clientY: y,
        })
      );
    }

    const targetEl = getElementAtPoint(toX, toY) || el;
    targetEl.dispatchEvent(
      new MouseEvent('mouseup', {
        bubbles: true,
        clientX: toX,
        clientY: toY,
      })
    );
  }

  function captureAndSendScreenshot() {
    // Use html2canvas-like approach via canvas
    // For simplicity, we capture the current viewport via a canvas snapshot
    try {
      const canvas = document.createElement('canvas');
      const width = window.innerWidth;
      const height = window.innerHeight;
      canvas.width = width;
      canvas.height = height;

      // We serialize the DOM to SVG → canvas
      const svgString = new XMLSerializer().serializeToString(
        document.documentElement
      );
      const svgBlob = new Blob(
        [
          `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">
            <foreignObject width="100%" height="100%">
              ${svgString}
            </foreignObject>
          </svg>`,
        ],
        { type: 'image/svg+xml' }
      );
      const svgUrl = URL.createObjectURL(svgBlob);
      const img = new Image();
      img.onload = () => {
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0);
        URL.revokeObjectURL(svgUrl);
        const dataUrl = canvas.toDataURL('image/png');
        window.parent.postMessage(
          {
            source: SOURCE_ID,
            type: 'screenshot',
            screenshot: dataUrl,
          },
          '*'
        );
      };
      img.onerror = () => {
        URL.revokeObjectURL(svgUrl);
        // Fallback: send empty screenshot marker
        window.parent.postMessage(
          {
            source: SOURCE_ID,
            type: 'screenshot',
            screenshot: '',
          },
          '*'
        );
      };
      img.src = svgUrl;
    } catch (err) {
      console.error('Screenshot capture failed:', err);
      window.parent.postMessage(
        {
          source: SOURCE_ID,
          type: 'screenshot',
          screenshot: '',
        },
        '*'
      );
    }
  }

  console.log('[UI Navigator] Content script loaded');
})();
