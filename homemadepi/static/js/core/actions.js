/* Connects HTML to code without inline JavaScript.

   <button data-on-click="refresh"> runs the function registered as "refresh", which is
   given the element and the event. It works for elements added later too. Use other
   data- attributes to pass values, such as data-id. */
const EVENTS = { click: 'onClick', change: 'onChange', input: 'onInput', submit: 'onSubmit' };
const handlers = {};

export function registerActions(actions) {
    Object.assign(handlers, actions);
}

export function startActions() {
    for (const [type, key] of Object.entries(EVENTS)) {
        document.addEventListener(type, event => {
            const el = event.target.closest?.(`[data-on-${type}]`);
            if (!el || el.disabled) return;
            const handler = handlers[el.dataset[key]];
            if (!handler) throw new Error(`No action registered for "${el.dataset[key]}"`);
            handler(el, event);
        });
    }
}

/** Run `handler` when Enter is pressed in the input with this id. */
export function onEnter(inputId, handler) {
    document.getElementById(inputId)?.addEventListener('keydown', event => {
        if (event.key === 'Enter' && !event.shiftKey) {
            event.preventDefault();
            handler();
        }
    });
}
