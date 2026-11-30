import { Link } from 'react-router-dom';
import { EmptyState } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';

export default function NotFound() {
  const { t } = useI18n();
  useDocumentTitle(t('Not found'));
  return (
    <div className="main-inner">
      <EmptyState title={t('This page isn’t here')} icon="search" action={<Link to="/" className="btn btn-primary">{t('Go to Today')}</Link>}>
        {t('The link may be old, or the record may have been removed. Press ⌘K to find what you were after.')}
      </EmptyState>
    </div>
  );
}
