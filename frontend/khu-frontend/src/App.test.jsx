vi.mock('./api', () => {
  const ok = (data) => () => Promise.resolve(data);
  return {
    __esModule: true,
    default: {
      get: ok({ data: {} }),
      post: ok({ data: {} }),
    },
    getLeagues: ok({ leagues: [] }),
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
    getTopScorers: ok({ scorers: [] }),
    getTournaments: ok({ tournaments: [] }),
    getTournament: ok({}),
    getMatchHistory: ok({ matches: [] }),
    getMatchNotices: ok({ notices: [] }),
    getSeasons: ok({ seasons: [] }),
    getSeason: ok({}),
    getHonours: ok({ honours: [] }),
    getLatestRoundup: ok({}),
    getAllStandings: ok({ standings: {} }),
    getPlayer: ok({}),
    playerPhotoUrl: (id) => id,
    getPlayoffBracket: ok({}),
    getTeamProfile: ok({}),
    getMatchDetail: ok({}),
    getAllTeamsFlat: ok({ teams: [] }),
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
    peekLatestRoundup: () => null,
    peekHighlights: () => null,
    peekTeamProfile: () => null,
    peekMatchDetail: () => null,
    peekTeamHistory: () => null,
    peekHeadToHead: () => null,
    peekTopScorers: () => null,
    peekPlayoffBracket: () => null,
    peekMatchHistory: () => null,
    peekHonours: () => null,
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

import { render, screen, waitFor } from '@testing-library/react';
import App from './App';

test('renders KHU app branding', async () => {
  render(<App />);
  await waitFor(() => {
    expect(screen.getByText(/Unofficial fan app/i)).toBeInTheDocument();
    expect(screen.getByAltText(/KHU Logo/i)).toBeInTheDocument();
  });
});
