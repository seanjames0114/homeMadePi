/* Shows alerts sent by the dashboard, even when it isn't open. It stores nothing and never touches page loads. */
self.addEventListener('push', event => {
    let message = {};
    try { message = event.data.json(); } catch {}
    event.waitUntil(self.registration.showNotification(message.title || 'Your home needs attention', {
        body: message.body || '', tag: message.tag || undefined, icon: '/static/icons/icon-192.png', badge: '/static/icons/icon-192.png',
    }));
});

self.addEventListener('notificationclick', event => {
    event.notification.close();
    event.waitUntil((async () => {
        const [open] = await self.clients.matchAll({ type: 'window' });
        return open ? open.focus() : self.clients.openWindow('/');
    })());
});
