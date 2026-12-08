// F1: every keyboard shortcut of the web interface.
import { h, dialog } from './ui.js';

export const SHORTCUTS = [
  ['Ctrl+N', 'New chat'], ['Ctrl+Shift+N', 'New brainstorming'], ['Ctrl+K', 'Search chats'],
  ['Alt+Up / Alt+Down', 'Previous / next chat'], ['Ctrl+1 … 6', 'Chats · Calendar · To-do · E-mail · Daily Paper · Notes'], ['Ctrl+,', 'Settings'],
  ['Ctrl+B', 'Show / hide the sidebar'], ['Enter', 'Send (Shift+Enter: new line)'], ['Up (empty message)', 'Edit the last message'],
  ['Esc', 'Stop the reply'], ['Alt+Y / Alt+N / Alt+A', 'Allow / deny / always allow the approval card'],
  ['Hold F11 or Ctrl+Space', 'Voice input'], ['Calendar: d w m a', 'Day · week · month · schedule'],
  ['Calendar: t j k c', 'Today · next · previous · new event'], ['To-do: n', 'New task'],
  ['Ctrl+Shift+M', 'Choose the model of this chat'], ['@claude · @codex · @pi · @local', 'At the start of a message: send it to that AI (Tab completes)'],
  ['Ctrl+Shift+F', 'Full access on / off'], ['More menu', 'Help, chat actions, detach / dock'], ['F1', 'This list'],
];

export function shortcutsHelp() {
  dialog('Keyboard shortcuts', h('div', {}, SHORTCUTS.map(([k, t]) => h('div', { class: 'list-row' },
    h('div', { class: 'grow' }, t), h('kbd', {}, k)))), [{ label: 'Close' }]);
}
