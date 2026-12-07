
function formatPrice(value) {
  if (value === null || value === undefined) return '—'

  return new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value)
}

function formatChange(value) {
  if (value === null || value === undefined) return '—'

  return `${value > 0 ? '+' : ''}${value.toFixed(2)}%`
}

function MarketSnapshotRow({ quote }) {
  if (!quote) return null

  const changeClass = !quote.available
    ? 'unavailable'
    : quote.change_percent > 0
      ? 'positive'
      : quote.change_percent < 0
        ? 'negative'
        : 'neutral'

  return (
    <div className="market-row">
      <span>{quote.name}</span>

      <span className={changeClass}>
        {quote.available
          ? formatChange(quote.change_percent)
          : 'Unavailable'}
      </span>
    </div>
  )
}

function Sidebar({
  activePage,
  setActivePage,
  marketData,
}) {
  const indices = marketData?.indices

  return (
    <aside className="sidebar">

      <div className="brand">
        <div className="brand-icon">
          <svg
            viewBox="0 0 32 32"
            width="30"
            height="30"
            fill="none"
            xmlns="http://www.w3.org/2000/svg"
          >
            <path
              d="M5 25V18M12 25V11M19 25V15M26 25V6"
              stroke="currentColor"
              strokeWidth="2.5"
              strokeLinecap="round"
            />
            <path
              d="M4 8L11 13L18 9L27 4"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <circle cx="4" cy="8" r="2" fill="currentColor" />
            <circle cx="11" cy="13" r="2" fill="currentColor" />
            <circle cx="18" cy="9" r="2" fill="currentColor" />
            <circle cx="27" cy="4" r="2" fill="currentColor" />
          </svg>
        </div>

        <div>
          <h2>Stock Scanner</h2>
          <span>Research. Test. Trade Smarter.</span>
        </div>
      </div>

      <nav className="sidebar-menu">

        <div className="menu-item">
          Dashboard
        </div>

        <div className="menu-item">
          Scanner
        </div>

        <div className="menu-item">
          Strategy Inventor
        </div>

        <div
          className={`menu-item ${
            activePage === 'research' ? 'active' : ''
          }`}
          onClick={() => setActivePage('research')}
        >
          Research Cockpit
        </div>

        <div
          className={`menu-item ${
            activePage === 'ai-research' ? 'active' : ''
          }`}
          onClick={() => setActivePage('ai-research')}
        >
          AI Research Assistant
        </div>

        <div
          className={`menu-item ${
            activePage === 'experiments' ? 'active' : ''
          }`}
          onClick={() => setActivePage('experiments')}
        >
          Experiment History
        </div>

        <div
          className={`menu-item ${
            activePage === 'strategies' ? 'active' : ''
          }`}
          onClick={() => setActivePage('strategies')}
        >
          Strategy Library
        </div>

        <div
          className={`menu-item ${
            activePage === 'live-trading' ? 'active' : ''
          }`}
          onClick={() => setActivePage('live-trading')}
        >
          Live Trading
        </div>

        <div className="menu-item">
          Portfolio
        </div>

        <div className="menu-item">
          Watchlist
        </div>

        <div className="menu-item">
          Market Overview
        </div>

        <div className="menu-item">
          Settings
        </div>

      </nav>

      <div className="market-snapshot">
        <h3>Market Snapshot</h3>

        {indices ? (
          <>
            <MarketSnapshotRow quote={indices.nifty_50} />
            <MarketSnapshotRow quote={indices.nifty_bank} />
            <MarketSnapshotRow quote={indices.nifty_midcap} />
          </>
        ) : (
          <div className="market-snapshot-loading">
            Connecting to market data…
          </div>
        )}
      </div>

    </aside>
  )
}

export default Sidebar
