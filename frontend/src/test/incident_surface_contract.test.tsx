import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { Surface, SurfaceBody } from '../components/system/Surface';

describe('incident content uses the shared Surface contract', () => {
  it('keeps header actions operable and status content accessible', () => {
    let acknowledged = false;
    render(<Surface title="What fired" tone="accent" aside={<button onClick={() => { acknowledged = true; }}>Acknowledge</button>}>
      <SurfaceBody role="status">Counter and history disagree.</SurfaceBody>
    </Surface>);
    expect(screen.getByRole('status')).toHaveTextContent('Counter and history disagree.');
    fireEvent.click(screen.getByRole('button', { name: 'Acknowledge' }));
    expect(acknowledged).toBe(true);
    expect(screen.getByRole('heading', { name: 'What fired' }).closest('section')).toHaveClass('border-accent');
  });
});
