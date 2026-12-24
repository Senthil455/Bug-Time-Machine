import type { RouteObject } from 'react-router-dom'
import { AppLayout } from './layout/AppLayout'
import { DashboardPage } from './pages/DashboardPage'
import { NewInvestigationPage } from './pages/NewInvestigationPage'
import { InvestigationWorkspacePage } from './pages/InvestigationWorkspacePage'
import { TimelinePage } from './pages/TimelinePage'
import { HypothesesPage } from './pages/HypothesesPage'
import { LabPage } from './pages/LabPage'
import { ReportPage } from './pages/ReportPage'
import { BenchmarksPage } from './pages/BenchmarksPage'
import { NotFoundPage } from './pages/NotFoundPage'

/** Route table shared by the app and the test suite. */
export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: 'new', element: <NewInvestigationPage /> },
      { path: 'benchmarks', element: <BenchmarksPage /> },
      { path: 'investigations/:id', element: <InvestigationWorkspacePage /> },
      { path: 'investigations/:id/timeline', element: <TimelinePage /> },
      { path: 'investigations/:id/hypotheses', element: <HypothesesPage /> },
      { path: 'investigations/:id/lab', element: <LabPage /> },
      { path: 'investigations/:id/report', element: <ReportPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]
