/* The Spotify player on the Media page. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { config } from '../core/config.js';
import { setText } from '../core/html.js';
import { toast } from '../core/toast.js';

const REFRESH_MS = 5000;
const NEXT_REPEAT_MODE = { off: 'context', context: 'track', track: 'off' };

let refreshTimer = null;
let volumeTimer = null;
let playback = {};

export async function fetchSpotify() {
    if (!config.spotifyConfigured) return;
    try {
        const state = await api('/api/spotify/current');
        if (!state.authenticated) { showSignIn(); return; }
        if (state.error) return;
        playback = state;
        showPlayer(state);
        refreshTimer ??= setInterval(fetchSpotify, REFRESH_MS);
    } catch { showSignIn(); }
}

function showSignIn() {
    document.getElementById('spotify-auth').style.display = 'flex';
    document.getElementById('spotify-player').style.display = 'none';
    clearInterval(refreshTimer);
    refreshTimer = null;
}

function showPlayer(state) {
    document.getElementById('spotify-auth').style.display = 'none';
    document.getElementById('spotify-player').style.display = 'flex';

    setText('track-name', state.track || 'Not playing');
    setText('track-artist', state.artist || '—');
    setText('track-album', state.album || '—');
    setText('spotify-device', state.device || '');

    const art = document.getElementById('album-art');
    if (state.album_art) art.src = state.album_art;
    art.style.display = state.album_art ? 'block' : 'none';
    document.getElementById('album-placeholder').style.display = state.album_art ? 'none' : 'flex';

    const percent = state.duration_ms ? (state.progress_ms / state.duration_ms) * 100 : 0;
    document.getElementById('prog-fill').style.width = percent + '%';
    setText('prog-current', formatTime(state.progress_ms || 0));
    setText('prog-total', formatTime(state.duration_ms || 0));

    document.getElementById('play-icon').className = state.playing ? 'fas fa-pause' : 'fas fa-play';
    document.getElementById('btn-shuffle').classList.toggle('active', !!state.shuffle);
    document.getElementById('btn-repeat').classList.toggle('active', !!state.repeat && state.repeat !== 'off');

    const volume = state.volume ?? 50;
    document.getElementById('vol-slider').value = volume;
    setText('vol-value', volume + '%');
}

function formatTime(ms) {
    const seconds = Math.floor(ms / 1000);
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

const control = (action, value) => send('POST', '/api/spotify/control', { action, value });

async function spotifyAction(button) {
    let action = button.dataset.command, value;
    if (action === 'playpause') action = playback.playing ? 'pause' : 'play';
    if (action === 'shuffle') value = !playback.shuffle;
    if (action === 'repeat') value = NEXT_REPEAT_MODE[playback.repeat || 'off'];
    try {
        await control(action, value);
        setTimeout(fetchSpotify, 300);
    } catch (e) { toast('Spotify: ' + e.message, 'error'); }
}

function setVolume(slider) {
    setText('vol-value', slider.value + '%');
    clearTimeout(volumeTimer);
    volumeTimer = setTimeout(() => control('volume', parseInt(slider.value)).catch(() => {}), 400);
}

registerActions({ spotifyAction, setVolume });
