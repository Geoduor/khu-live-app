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
    peekOnThisDay: () => null,
    getAllStandings: ok({ standings: {} }),
    getPlayer: ok({}),
    playerPhotoUrl: (id) => id,
    getPlayoffBracket: ok({}),
    getTeamProfile: ok({}),
    getMatchDetail: ok({}),
    getAllTeamsFlat: ok({ teams: [{ name: 'Butali Warriors', team_url: 'u1', league: 'Premier League Men' }] }),
    updatePushFavorites: ok({}),
    refreshData: ok({}),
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
import { getLeagues } from './api';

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
