
import { useEffect, useState } from 'react'
import './App.css'

import Sidebar from './components/Sidebar'
import TopBar from './components/TopBar'

import ResearchConfig from './components/ResearchConfig'
import AIResearchAssistant from './components/AIResearchAssistant'

import ExperimentHistory from './components/experiments/ExperimentHistory'
import ExperimentDetail from './components/experiments/ExperimentDetail'

import StrategyLibrary from './components/strategies/StrategyLibrary'
import StrategyDetail from './components/strategies/StrategyDetail'

import LiveTrading from './components/LiveTrading'

const API_BASE_URL =
    import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

function App() {
    const [activePage, setActivePage] =
        useState('research')

    const [selectedExperimentId, setSelectedExperimentId] =
        useState(null)

    const [selectedStrategy, setSelectedStrategy] =
        useState(null)

    const [marketData, setMarketData] = useState(null)
    const [theme, setTheme] = useState(
        () => window.localStorage.getItem('stockscanner-theme') || 'light'
    )

    useEffect(() => {
        document.documentElement.dataset.theme = theme
        window.localStorage.setItem('stockscanner-theme', theme)
    }, [theme])

    function toggleTheme() {
        setTheme(current => current === 'dark' ? 'light' : 'dark')
    }
    const [marketError, setMarketError] = useState('')

    // --------------------------------------------------
    // MARKET DATA
    // --------------------------------------------------

    useEffect(() => {
        let active = true

        async function loadMarketData() {
            try {
                const response = await fetch(
                    `${API_BASE_URL}/market/overview`
                )

                if (!response.ok) {
                    throw new Error(
                        `Market API returned ${response.status}`
                    )
                }

                const data = await response.json()

                if (active) {
                    setMarketData(data)
                    setMarketError('')
                }
            } catch (error) {
                if (active) {
                    setMarketError(error.message)
                }
            }
        }

        loadMarketData()

        const intervalId = window.setInterval(
            loadMarketData,
            60_000
        )

        return () => {
            active = false
            window.clearInterval(intervalId)
        }
    }, [])

    // --------------------------------------------------
    // EXPERIMENT NAVIGATION
    // --------------------------------------------------

    function openExperiment(experiment) {
        setSelectedExperimentId(
            experiment.experiment_id
        )

        setActivePage('experiment-detail')
    }

    function backToExperimentHistory() {
        setSelectedExperimentId(null)

        setActivePage('experiments')
    }

    // --------------------------------------------------
    // STRATEGY NAVIGATION
    // --------------------------------------------------

    function openStrategy(strategy) {
        setSelectedStrategy(strategy)

        setActivePage('strategy-detail')
    }

    function backToStrategyLibrary() {
        setSelectedStrategy(null)

        setActivePage('strategies')
    }

    // --------------------------------------------------
    // PAGE RENDERING
    // --------------------------------------------------

    function renderPage() {
        switch (activePage) {

            case 'research':
                return <ResearchConfig />

            case 'ai-research':
                return <AIResearchAssistant />

            case 'experiments':
                return (
                    <ExperimentHistory
                        onOpenExperiment={openExperiment}
                    />
                )

            case 'experiment-detail':
                return (
                    <ExperimentDetail
                        experimentId={selectedExperimentId}
                        onBack={backToExperimentHistory}
                    />
                )

            case 'strategies':
                return (
                    <StrategyLibrary
                        onOpenStrategy={openStrategy}
                    />
                )

            case 'strategy-detail':
                return (
                    <StrategyDetail
                        strategy={selectedStrategy}
                        onBack={backToStrategyLibrary}
                    />
                )

            case 'live-trading':
                return <LiveTrading />

            default:
                return <ResearchConfig />
        }
    }

    return (
        <div className="app">

            <Sidebar
                activePage={activePage}
                setActivePage={setActivePage}
                marketData={marketData}
                theme={theme}
            />

            <div className="workspace">

                <TopBar
                    marketData={marketData}
                    marketError={marketError}
                    theme={theme}
                    onToggleTheme={toggleTheme}
                />

                <main className="main-content">
                    {renderPage()}
                </main>

            </div>

        </div>
    )
}

export default App
