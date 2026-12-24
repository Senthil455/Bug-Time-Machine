import { Link } from 'react-router-dom'
import { PageHeader } from '../components/PageHeader'
import { EmptyState } from '../components/states'
import { SearchX } from 'lucide-react'

export function NotFoundPage() {
  return (
    <div>
      <PageHeader title="Page not found" />
      <EmptyState
        icon={SearchX}
        title="This route does not exist"
        description="The page you requested is not part of the investigation console."
      >
        <Link to="/" className="btn-primary mt-1">
          Return to dashboard
        </Link>
      </EmptyState>
    </div>
  )
}
