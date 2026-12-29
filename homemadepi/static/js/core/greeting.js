/** "Good morning", "Good afternoon" or "Good evening", by this device's clock. */
export function greeting() {
    const hour = new Date().getHours();
    return hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
}
