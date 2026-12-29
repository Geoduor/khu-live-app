/** Small line icons used instead of emoji. Emoji are drawn differently on every phone and read as clip-art;
 *  these follow the text colour and size like the rest of the app. Decorative: the words beside them carry the meaning. */
const Svg = ({ size = 16, className = "", children }) => (
  <svg className={`ic ${className}`.trim()} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">{children}</svg>
);

export const TrophyIcon = (p) => (
  <Svg {...p}><path d="M8 4h8v5a4 4 0 0 1-8 0V4z" /><path d="M8 6H5.5a2.5 2.5 0 0 0 2.6 4M16 6h2.5a2.5 2.5 0 0 1-2.6 4" /><path d="M12 13v4M9 20h6M10 17h4" /></Svg>
);
export const PinIcon = (p) => (
  <Svg {...p}><path d="M12 21s-6.5-5.6-6.5-10.5a6.5 6.5 0 0 1 13 0C18.5 15.4 12 21 12 21z" /><circle cx="12" cy="10.5" r="2.3" /></Svg>
);
export const CalendarIcon = (p) => (
  <Svg {...p}><rect x="3.5" y="5" width="17" height="15.5" rx="3" /><path d="M3.5 10h17M8 3v4M16 3v4" /></Svg>
);
export const PaperIcon = (p) => (
  <Svg {...p}><path d="M4 5h13v13a2 2 0 0 0 2 2H6a2 2 0 0 1-2-2V5z" /><path d="M17 9h3v9a2 2 0 0 1-2 2" /><path d="M7.5 9h6M7.5 12.5h6M7.5 16h3.5" /></Svg>
);
export const ChartIcon = (p) => (
  <Svg {...p}><path d="M4 17l5-6 4 3.5L20 6" /><path d="M15.5 6H20v4.5" /><path d="M4 21h16" /></Svg>
);
export const TargetIcon = (p) => (
  <Svg {...p}><circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="12" r="4.5" /><circle cx="12" cy="12" r=".5" /></Svg>
);
/** A team on the pitch. */
export const TeamIcon = (p) => (
  <Svg {...p}><circle cx="12" cy="4.5" r="2" /><circle cx="5" cy="11" r="2" /><circle cx="19" cy="11" r="2" /><circle cx="12" cy="13" r="2" /><circle cx="12" cy="20" r="2" /></Svg>
);
export const WarningIcon = (p) => (
  <Svg {...p}><path d="M12 4 2.8 19.5h18.4L12 4z" /><path d="M12 10v4.2M12 17.1v.1" /></Svg>
);
/** The sky over a game, by the names weather.py gives it (MatchWeather.jsx). */
const Cloud = () => <path d="M7.5 16h9a4 4 0 0 0 .7-7.94A5.5 5.5 0 0 0 6.6 9.1 3.5 3.5 0 0 0 7.5 16z" />;
export const SKY_ICONS = {
  sun: (p) => <Svg {...p}><circle cx="12" cy="12" r="4.2" /><path d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M5.3 5.3l1.5 1.5M17.2 17.2l1.5 1.5M18.7 5.3l-1.5 1.5M6.8 17.2l-1.5 1.5" /></Svg>,
  suncloud: (p) => <Svg {...p}><path d="M8 1.8v1M1.8 8h1M3.6 3.6l.7.7M12.4 3.6l-.7.7M5.6 10a3.1 3.1 0 0 1 4.6-4.1" /><path d="M8.5 20h8a3.7 3.7 0 0 0 .7-7.33A5 5 0 0 0 7.6 13.6 3.2 3.2 0 0 0 8.5 20z" /></Svg>,
  cloud: (p) => <Svg {...p}><g transform="translate(0 1)"><Cloud /></g></Svg>,
  fog: (p) => <Svg {...p}><g transform="translate(0 -1.5)"><Cloud /></g><path d="M5 18h14M7.5 21.5h9" /></Svg>,
  rain: (p) => <Svg {...p}><g transform="translate(0 -1.5)"><Cloud /></g><path d="M8 18l-1 3M12.3 18l-1 3M16.6 18l-1 3" /></Svg>,
  storm: (p) => <Svg {...p}><g transform="translate(0 -1.5)"><Cloud /></g><path d="M12.6 17.2l-2.1 2.6h3l-2.1 2.6" /></Svg>,
};
/** The iPhone Share button (a box with an arrow out of the top), for "tap Share" instructions. */
export const ShareIosIcon = (p) => (
  <Svg {...p}><path d="M12 3.5v10.5M8.5 7 12 3.5 15.5 7" /><path d="M8 10.5H6.5A1.5 1.5 0 0 0 5 12v7.5A1.5 1.5 0 0 0 6.5 21h11a1.5 1.5 0 0 0 1.5-1.5V12a1.5 1.5 0 0 0-1.5-1.5H16" /></Svg>
);
