'use strict';

const board = document.querySelector('#team-bracket');
const tabs = [...board.querySelectorAll('[role=tab]')];
const focusButton = board.querySelector('.focus');
const dialog = document.querySelector('#tie-dialog');
const detail = document.querySelector('#tie-detail');

function selectTab(tab) {
    for (const candidate of tabs) {
        const selected = candidate === tab;
        candidate.setAttribute('aria-selected', selected);
        candidate.tabIndex = selected ? 0 : -1;
        document.getElementById(candidate.getAttribute('aria-controls')).hidden = !selected;
    }
}

for (const [index, tab] of tabs.entries()) {
    tab.addEventListener('click', () => selectTab(tab));
    tab.addEventListener('keydown', event => {
        const targets = {
            ArrowLeft: (index - 1 + tabs.length) % tabs.length,
            ArrowRight: (index + 1) % tabs.length,
            Home: 0,
            End: tabs.length - 1,
        };
        if (!Object.hasOwn(targets, event.key)) return;
        event.preventDefault();
        const target = tabs[targets[event.key]];
        selectTab(target);
        target.focus();
    });
}

focusButton.addEventListener('click', () => {
    const pressed = focusButton.getAttribute('aria-pressed') !== 'true';
    focusButton.setAttribute('aria-pressed', pressed);
    board.classList.toggle('focus-china', pressed);
});

function filterGroup(teamButton) {
    const group = teamButton.closest('.group');
    const cards = document.getElementById(teamButton.getAttribute('aria-controls'));
    const selected = teamButton.getAttribute('aria-pressed') !== 'true';
    const team = teamButton.dataset.filterTeam;

    for (const button of group.querySelectorAll('button[data-filter-team]')) {
        button.setAttribute('aria-pressed', selected && button === teamButton);
    }
    cards.toggleAttribute('data-filtered', selected);
    let visible = 0;
    for (const card of cards.querySelectorAll('.tie-card')) {
        const selectedSide = selected ? [card.dataset.teamA, card.dataset.teamB].indexOf(team) : -1;
        card.hidden = selected && selectedSide === -1;
        for (const [index, row] of card.querySelectorAll('.player').entries()) {
            row.classList.toggle('selected-team', index === selectedSide);
        }
        visible += Number(!card.hidden);
    }
    const name = teamButton.querySelector('.name').textContent;
    group.querySelector('.group-filter-status').textContent = selected ? '仅显示' + name + ' · ' + visible + ' 场' : '';
}

board.addEventListener('click', event => {
    const teamButton = event.target.closest('button[data-filter-team]');
    if (teamButton) {
        filterGroup(teamButton);
        return;
    }
    const card = event.target.closest('button[data-detail]');
    if (!card) return;
    const template = document.getElementById(card.dataset.detail);
    detail.replaceChildren(template.content.cloneNode(true));
    dialog.showModal();
});

function isBackdrop(event) {
    if (event.target !== dialog) return false;
    // The browser also targets the dialog itself for clicks on the backdrop.
    const {left, right, top, bottom} = dialog.getBoundingClientRect();
    return event.clientX < left || event.clientX >= right ||
        event.clientY < top || event.clientY >= bottom;
}

let pressedBackdrop = false;
dialog.addEventListener('pointerdown', event => {
    pressedBackdrop = isBackdrop(event);
});

dialog.addEventListener('click', event => {
    // Keep the dialog open if the click started inside, for example while selecting text.
    if (event.detail > 0 && pressedBackdrop && isBackdrop(event)) {
        dialog.close();
        return;
    }
    const link = event.target.closest('a[data-origin-kind]');
    if (!link) return;
    const target = document.getElementById(link.hash.slice(1));
    if (!target) return;

    event.preventDefault();
    dialog.close();
    for (let section = target.closest('details'); section; section = section.parentElement.closest('details')) {
        section.open = true;
    }
    target.scrollIntoView({block: 'nearest', inline: 'nearest'});
    target.focus({preventScroll: true});
});
