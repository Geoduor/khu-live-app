vi.mock('./api', () => {
  const ok = (data) => () => Promise.resolve(data);
  return {
    __esModule: true,
    default: {
      get: ok({ data: {} }),
      post: ok({ data: {} }),
    },
    getLeagues: vi.fn(ok({ leagues: [{ key: 'premier_league_men', name: 'Premier League Men', short: 'PLM' }] })),
    getStandings: ok({ standings: [] }),
    getFixtures: ok({ fixtures: [] }),
    getResults: ok({ results: [] }),
    getLiveMatches: ok({ live: [] }),
    getHealth: ok({ status: 'ok' }),
    getSponsors: ok({ sponsors: [] }),
    sponsorLogoUrl: (id) => id,
    getShopStores: ok({ stores: [] }),
    getShopStore: ok({}),
    shopImageUrl: (id) => id,
    shopLogoUrl: (id) => id,
    createShopOrder: ok({}),
    getShopOrder: ok({}),
    getStats: () => Promise.reject(new Error("offline")),
    getTournaments: ok({ tournaments: [] }),
    getTournament: ok({}),
    getMatchHistory: ok({ matches: [] }),
    getMatchNotices: ok({ notices: [] }),
    getSeasons: ok({ seasons: [] }),
    getSeason: ok({}),
    getLatestRoundup: ok({}),
    getKhuNews: ok({ items: [] }),
    peekKhuNews: () => null,
    getOnThisDay: ok({ day: '', games: [] }),
    getSearchIndex: ok({ clubs: [{ name: 'Butali Warriors', url: 'https://www.kenyahockeyunion.org/joomsport_team/butali-warriors/', league: 'PLM', logo: '' }], players: [], cups: [] }),
    peekSearchIndex: () => null,
    apiLink: (p) => p,
    peekOnThisDay: () => null,
    getKenya: vi.fn(ok({ teams: [], next: null })),
    peekKenya: () => null,
    getKenyaTeam: ok({ team: 'men-u21', name: 'Kenya under-21 men', next: null, events: [], finishes: [], kinds: [] }),
    peekKenyaTeam: () => null,
    getAllStandings: ok({ standings: {} }),
    getPlayer: ok({}),
    playerPhotoUrl: (id) => id,
    getPlayoffBracket: ok({}),
    getTeamProfile: ok({}),
    getMatchDetail: ok({}),
    getAllTeamsFlat: ok({ teams: [{ name: 'Butali Warriors', team_url: 'u1', league: 'Premier League Men' }, { name: 'Kisumu Queens', team_url: '', league: 'Premier League Women' }] }),
    refreshData: ok({}),
    fetchAhead: ok(),
    teamLogoUrl: (url) => url,
    getHighlights: ok({ videos: [] }),
    ytThumbUrl: (id) => id,
    getTeamHistory: ok({ seasons: [] }),
    getHeadToHead: ok({ played: 0, matches: [] }),
    peek: () => null,
    peekLeagues: () => null,
    peekFixtures: () => null,
    peekResults: () => null,
    peekAllStandings: () => null,
    peekLeaders: () => ({}),
    leadersOf: () => ({}),
    peekAllTeamsFlat: () => null,
    peekLatestRoundup: () => null,
    peekHighlights: () => null,
    peekTeamProfile: () => null,
    peekMatchDetail: () => null,
    peekTeamHistory: () => null,
    peekHeadToHead: () => null,
    peekStats: () => null,
    peekPlayoffBracket: () => null,
    peekMatchHistory: () => null,
    peekSeasons: () => null,
    peekSeason: () => null,
    getMoves: ok({ season: '2026', moves: [] }),
    peekMoves: () => null,
    peekTournaments: () => null,
  };
});

vi.mock('./hooks/usePushNotifications', () => ({
  usePushNotifications: () => ({
    permission: 'default',
    isSubscribed: false,
    loading: false,
    supported: false,
    subscribe: () => {},
    unsubscribe: () => {},
  }),
}));

import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import App from './App';
import { getKenya, getLeagues } from './api';

test('renders KHU app branding', async () => {
  render(<App />);
  await waitFor(() => {
    expect(screen.getByText(/Unofficial fan app/i)).toBeInTheDocument();
    expect(screen.getByAltText(/KHU Logo/i)).toBeInTheDocument();
  });
});

test('the team picker opens only when the "Follow your club" card is tapped', async () => {
  localStorage.clear();
  render(<App />);
  const card = await screen.findByText('Follow your club to see its next match here');
  await screen.findByText('Premier League Men', { selector: '.hm-league-name' }); // the leagues have arrived
  expect(screen.queryByText('Which teams do you follow?')).toBeNull();
  fireEvent.click(card);
  fireEvent.click(await screen.findByText('Butali Warriors', { selector: '.onboarding-team-name' }));
  fireEvent.click(screen.getByText('Follow 1 team'));
  expect(screen.queryByText('Which teams do you follow?')).toBeNull();
  expect(screen.getByText('Butali Warriors')).toBeInTheDocument();
  expect(screen.queryByText('Follow your club to see its next match here')).toBeNull();
  localStorage.clear();
});

test("Kenya's coming tournament on the home screen opens the team's page in the Cups tab", async () => {
  const day = new Date(Date.now() + 5 * 86400000).toISOString().slice(0, 10);
  const next = { id: 'jac.men', team: 'men-u21', name: 'Junior Africa Cup', place: 'Nairobi', start: day, end: day, tid: 'jac', out: false, game: null };
  getKenya.mockResolvedValueOnce({ teams: [{ key: 'men-u21', short: 'U21 men', next }], next });
  render(<App />);
  fireEvent.click(await screen.findByText('Junior Africa Cup'));
  expect(await screen.findByRole('heading', { name: 'Kenya under-21 men' })).toBeInTheDocument();
  expect(window.location.hash).toBe('#/tournaments/kenya/men-u21');
  fireEvent.click(screen.getByRole('button', { name: 'Champions' }));
  expect(window.location.hash).toBe('#/tournaments/past');
  window.location.hash = '';
});

test('a club without a KHU page can be followed and opened by its name', async () => {
  localStorage.clear();
  render(<App />);
  fireEvent.click(await screen.findByText('Follow your club to see its next match here'));
  fireEvent.click(await screen.findByText('Kisumu Queens', { selector: '.onboarding-team-name' }));
  fireEvent.click(screen.getByText('Follow 1 team'));
  fireEvent.click(await screen.findByText('Kisumu Queens'));
  await waitFor(() => expect(window.location.hash).toBe('#/?o=team&n=Kisumu+Queens'));
  fireEvent.click(await screen.findByRole('button', { name: /Back/ }));
  localStorage.clear();
});

test('search from the top bar: open a club, and Back returns to what was typed', async () => {
  window.location.hash = '';
  render(<App />);
  fireEvent.click(await screen.findByRole('button', { name: 'Search' }));
  fireEvent.change(await screen.findByRole('textbox', { name: /Search clubs/ }), { target: { value: 'buta' } });
  fireEvent.click(await screen.findByRole('button', { name: /Butali Warriors/ }));
  await waitFor(() => expect(window.location.hash).toContain('o=team'));
  fireEvent.click(await screen.findByRole('button', { name: /Back/ }));
  expect(await screen.findByRole('textbox', { name: /Search clubs/ })).toHaveValue('buta');
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'premier men' } });
  fireEvent.click(await screen.findByRole('button', { name: /Premier League Men/ }));
  expect(await screen.findByText('League table')).toBeInTheDocument(); // a league is a tab, not a page on top
  expect(screen.queryByRole('textbox')).toBeNull();
  fireEvent.click(screen.getAllByRole('link', { name: 'Home' })[0]);
  localStorage.clear();
});

test('the bell opens the page with what is followed', async () => {
  render(<App />);
  fireEvent.click(await screen.findByRole('button', { name: 'Following and alerts (off)' }));
  expect(await screen.findByRole('heading', { name: 'Following' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Add clubs' }));
  fireEvent.click(await screen.findByText('Butali Warriors', { selector: '.onboarding-team-name' }));
  fireEvent.click(screen.getByText('Follow 1 team'));
  expect(await screen.findByRole('button', { name: 'Stop following Butali Warriors' })).toBeInTheDocument();
  localStorage.clear();
  window.location.hash = '';
});

test('the bottom bar is made of links that open the screens in place', async () => {
  render(<App />);
  const table = (await screen.findAllByRole('link', { name: 'Table' }))[0];
  expect(table).toHaveAttribute('href', '/leagues/');
  fireEvent.click(table);
  expect(await screen.findByText('League table')).toBeInTheDocument();
  expect(table).toHaveAttribute('aria-current', 'page');
});

test('while the server is not answering, the page still says what it is and where to go', async () => {
  getLeagues.mockImplementation(() => Promise.reject(new Error('down')));
  const quiet = vi.spyOn(console, 'error').mockImplementation(() => {});
  render(<App />);
  expect(await screen.findByText('Getting the latest scores…')).toBeInTheDocument();
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Kenya hockey scores, fixtures and league tables');
  expect(screen.getByText('League tables')).toHaveAttribute('href', '/leagues/');
  quiet.mockRestore();
});
