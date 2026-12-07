
function formatPrice(value) {
  if (value === null || value === undefined) return '—'

  return new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value)
}

function formatChange(value) {
  if (value === null || value === undefined) return '—'

  const prefix = value > 0 ? '+' : ''

  return `${prefix}${value.toFixed(2)}%`
}

function MarketQuote({ quote }) {
  if (!quote) return null

  const changeClass =
    !quote.available
      ? 'unavailable'
      : quote.change_percent > 0
        ? 'positive'
        : quote.change_percent < 0
          ? 'negative'
          : 'neutral'

  return (
    <div className="topbar-market">
      <span>{quote.name}</span>

      <strong>
        {quote.available
          ? formatPrice(quote.price)
          : 'Unavailable'}
      </strong>

      <small className={changeClass}>
        {quote.available
          ? formatChange(quote.change_percent)
          : '—'}
      </small>
    </div>
  )
}

function TopBar({ marketData, marketError, theme, onToggleTheme }) {
  const market = marketData?.market

  const statusClass = market?.color || 'red'

  const nifty50 = marketData?.indices?.nifty_50
  const niftyBank = marketData?.indices?.nifty_bank

  return (
    <header className="topbar">

      <div className="topbar-left">
        <div className="page-label">
          RESEARCH WORKSTATION
        </div>

        <div className={`market-status ${statusClass}`}>
          <span className="status-dot" />
          {market?.label || 'MARKET STATUS UNAVAILABLE'}
        </div>
      </div>

      <div className="topbar-right">

        <MarketQuote quote={nifty50} />

        <MarketQuote quote={niftyBank} />

        <div className="topbar-market-source">
          {marketError
            ? 'DATA CONNECTION ERROR'
            : marketData?.fetched_at
              ? `Updated ${new Date(
                  marketData.fetched_at
                ).toLocaleTimeString('en-IN', {
                  hour: '2-digit',
                  minute: '2-digit',
                })}`
              : 'Connecting to market data…'}
        </div>

        <button
          className="theme-button"
          type="button"
          onClick={onToggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
        >
          {theme === 'dark' ? '☀' : '☾'}
        </button>

        <div className="user-profile">
          <div className="user-avatar">M</div>

          <div>
            <strong>Researcher</strong>
            <span>Personal Workspace</span>
          </div>
        </div>

      </div>

    </header>
  )
}

export default TopBar
