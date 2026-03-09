import React from 'react';

interface Props {
  page: number;
  totalPages: number;
  onPageChange: (page: number) => void;
}

export const PAGE_SIZE = 10;

export default function Pagination({ page, totalPages, onPageChange }: Props) {
  if (totalPages <= 1) return null;

  return (
    <div style={{
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      marginTop: 16,
      padding: '8px 0',
    }}>
      <span style={{ fontSize: 13, color: '#999' }}>
        Page {page} of {totalPages}
      </span>
      <div style={{ display: 'flex', gap: 4 }}>
        <button
          disabled={page === 1}
          onClick={() => onPageChange(page - 1)}
          style={{
            padding: '6px 12px',
            border: '1px solid #e0e0e0',
            borderRadius: 4,
            background: page === 1 ? '#f5f5f5' : '#fff',
            color: page === 1 ? '#ccc' : '#444',
            cursor: page === 1 ? 'default' : 'pointer',
            fontSize: 13,
          }}
        >
          Prev
        </button>
        {Array.from({ length: totalPages }, (_, i) => i + 1)
          .filter(p => p === 1 || p === totalPages || Math.abs(p - page) <= 1)
          .reduce<(number | '...')[]>((acc, p, i, arr) => {
            if (i > 0 && p - (arr[i - 1]) > 1) acc.push('...');
            acc.push(p);
            return acc;
          }, [])
          .map((p, i) =>
            p === '...' ? (
              <span key={`ellipsis-${i}`} style={{ padding: '6px 4px', fontSize: 13, color: '#999' }}>...</span>
            ) : (
              <button
                key={p}
                onClick={() => onPageChange(p)}
                style={{
                  padding: '6px 10px',
                  border: p === page ? '1px solid #1a73e8' : '1px solid #e0e0e0',
                  borderRadius: 4,
                  background: p === page ? '#e8f0fe' : '#fff',
                  color: p === page ? '#1a73e8' : '#444',
                  cursor: 'pointer',
                  fontSize: 13,
                  fontWeight: p === page ? 600 : 400,
                }}
              >
                {p}
              </button>
            )
          )}
        <button
          disabled={page === totalPages}
          onClick={() => onPageChange(page + 1)}
          style={{
            padding: '6px 12px',
            border: '1px solid #e0e0e0',
            borderRadius: 4,
            background: page === totalPages ? '#f5f5f5' : '#fff',
            color: page === totalPages ? '#ccc' : '#444',
            cursor: page === totalPages ? 'default' : 'pointer',
            fontSize: 13,
          }}
        >
          Next
        </button>
      </div>
    </div>
  );
}
