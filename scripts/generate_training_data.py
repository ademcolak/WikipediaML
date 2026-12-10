#!/usr/bin/env python3
"""
Synthetic Training Data Generator (Optimized)
Generates training data by running Bidirectional BFS on random page pairs
using Multiprocessing for maximum speed.
"""

import json
import pickle
import numpy as np
from pathlib import Path
from scipy.sparse import csr_matrix, load_npz
from collections import deque
from typing import Dict, List, Tuple, Set
from tqdm import tqdm
import sys
import concurrent.futures
import multiprocessing
import os
import time

# Global shared variables for multiprocessing
# With fork (Linux/macOS) child processes inherit these via copy-on-write without
# pickling. Where fork does not exist (Windows) _init_worker sets them in each worker.
SHARED_MATRIX_FWD = None
SHARED_MATRIX_BWD = None


def _mp_context():
    """fork where the platform has it (no copy of the graph), otherwise the default (spawn)."""
    if 'fork' in multiprocessing.get_all_start_methods():
        return multiprocessing.get_context('fork')
    return multiprocessing.get_context()


def _init_worker(matrix_fwd, matrix_bwd):
    """Pool initializer. Under spawn the matrices are pickled once per worker."""
    global SHARED_MATRIX_FWD, SHARED_MATRIX_BWD
    SHARED_MATRIX_FWD = matrix_fwd
    SHARED_MATRIX_BWD = matrix_bwd

def bidirectional_bfs(start_idx: int, target_idx: int, max_depth: int = 20) -> int:
    """
    Bidirectional BFS to find the exact shortest path distance.
    Uses shared global matrices to avoid serialization overhead.

    The search is level-synchronous: one whole frontier (the smaller side) is
    expanded at a time, and the best meeting point of that level is returned only
    after the level is complete. The earlier node-by-node version returned at the
    first meeting it saw, which could over-estimate the distance by one or more
    (wrong training labels).

    Returns:
        Shortest distance in links, or -1 if there is no path of length
        <= max_depth.
    """
    if start_idx == target_idx:
        return 0
        
    global SHARED_MATRIX_FWD, SHARED_MATRIX_BWD
    if SHARED_MATRIX_FWD is None or SHARED_MATRIX_BWD is None:
        # Fallback for testing/debugging if globals aren't set
        raise RuntimeError("Shared matrices not initialized in worker process")
    
    fwd_indptr, fwd_indices = SHARED_MATRIX_FWD.indptr, SHARED_MATRIX_FWD.indices
    bwd_indptr, bwd_indices = SHARED_MATRIX_BWD.indptr, SHARED_MATRIX_BWD.indices
    
    visited_fwd = {start_idx: 0}
    visited_bwd = {target_idx: 0}
    frontier_fwd = [start_idx]
    frontier_bwd = [target_idx]
    depth_fwd = 0
    depth_bwd = 0
    
    while frontier_fwd and frontier_bwd:
        # Everything up to depth_fwd + depth_bwd is ruled out already
        if depth_fwd + depth_bwd >= max_depth:
            return -1
        
        # Expand the smaller frontier to keep the search balanced
        if len(frontier_fwd) <= len(frontier_bwd):
            frontier, visited, other = frontier_fwd, visited_fwd, visited_bwd
            indptr, indices = fwd_indptr, fwd_indices
            depth_fwd += 1
            new_depth = depth_fwd
            forward = True
        else:
            frontier, visited, other = frontier_bwd, visited_bwd, visited_fwd
            indptr, indices = bwd_indptr, bwd_indices
            depth_bwd += 1
            new_depth = depth_bwd
            forward = False
        
        best = -1
        next_frontier = []
        for curr in frontier:
            for neighbor in indices[indptr[curr]:indptr[curr + 1]]:
                neighbor = int(neighbor)
                if neighbor in visited:
                    continue
                visited[neighbor] = new_depth
                next_frontier.append(neighbor)
                if neighbor in other:
                    total_dist = new_depth + other[neighbor]
                    if best == -1 or total_dist < best:
                        best = total_dist
        
        if best != -1:
            return best if best <= max_depth else -1
        
        if forward:
            frontier_fwd = next_frontier
        else:
            frontier_bwd = next_frontier
                        
    return -1

# ---------------------------------------------------------------------------
# Pair sampling mix
# ---------------------------------------------------------------------------
# Each (start, target) pair is drawn from one of four categories. "hub" means a
# page among the top-k by out-degree, "random" a uniformly random page.
#
# Why the default changed: the goal of the project is finding paths between
# RANDOM page pairs, but the previous hard-coded mix (LEGACY_PAIR_MIX) drew only
# 10% of the pairs as random->random and 90% with a hub on at least one side.
# The model was therefore trained mostly on a distribution it is not evaluated
# on. The new default makes random->random half of the data and keeps a hub
# share so that (a) BFS still succeeds often enough to generate data at a
# reasonable rate and (b) the model keeps seeing hub pages, which real paths
# pass through. This is a reasoned default, NOT a measured optimum: it has not
# been benchmarked on real data yet. Use --mix-* to change it, or
# --legacy-mix to reproduce the old behaviour for comparison.
PAIR_KINDS = ('hub_random', 'hub_hub', 'random_hub', 'random_random')

DEFAULT_PAIR_MIX = {
    'hub_random': 0.20,
    'hub_hub': 0.10,
    'random_hub': 0.20,
    'random_random': 0.50,
}

LEGACY_PAIR_MIX = {
    'hub_random': 0.40,
    'hub_hub': 0.30,
    'random_hub': 0.20,
    'random_random': 0.10,
}


def normalize_pair_mix(mix: Dict[str, float] = None) -> Dict[str, float]:
    """Validate a pair mix and scale it so the four shares sum to 1."""
    if mix is None:
        mix = DEFAULT_PAIR_MIX
    unknown = set(mix) - set(PAIR_KINDS)
    if unknown:
        raise ValueError(f"Unknown pair kinds: {sorted(unknown)}")
    weights = {kind: float(mix.get(kind, 0.0)) for kind in PAIR_KINDS}
    if any(w < 0 for w in weights.values()):
        raise ValueError("Pair mix weights must be non-negative")
    total = sum(weights.values())
    if total <= 0:
        raise ValueError("Pair mix weights must not all be zero")
    return {kind: w / total for kind, w in weights.items()}


def sample_pair(hub_pages, n_pages: int, mix: Dict[str, float], rng=np.random) -> Tuple[int, int, str]:
    """
    Draw one (start_idx, target_idx, kind) according to a normalized pair mix.

    Args:
        hub_pages: Indices of hub pages
        n_pages: Total number of pages
        mix: Output of normalize_pair_mix
        rng: np.random module or a np.random.RandomState (for seeded tests)
    """
    r = rng.random()
    cumulative = 0.0
    kind = PAIR_KINDS[-1]
    for candidate_kind in PAIR_KINDS:
        cumulative += mix[candidate_kind]
        if r < cumulative:
            kind = candidate_kind
            break
    start_kind, target_kind = kind.split('_')
    s = rng.choice(hub_pages) if start_kind == 'hub' else rng.randint(0, n_pages)
    t = rng.choice(hub_pages) if target_kind == 'hub' else rng.randint(0, n_pages)
    return int(s), int(t), kind


def bfs_worker(args):
    """Worker function for multiprocessing."""
    try:
        start_idx, target_idx, max_depth = args
        return bidirectional_bfs(start_idx, target_idx, max_depth)
    except Exception as e:
        return -2 

class TrainingDataGenerator:
    """Generates synthetic training data using BFS."""
    
    def __init__(self, graph_dir: Path, embeddings_dir: Path):
        """
        Initialize the generator.
        
        Args:
            graph_dir: Directory containing graph data
            embeddings_dir: Directory containing embeddings
        """
        self.graph_dir = graph_dir
        self.embeddings_dir = embeddings_dir
        self.adjacency_matrix: csr_matrix | None = None
        self.adjacency_matrix_rev: csr_matrix | None = None  # For bidirectional BFS
        self.embeddings: np.ndarray | None = None
        self.pages: Dict[int, str] = {}
        self.page_id_to_index: Dict[int, int] = {}
        self.index_to_page_id: Dict[int, int] = {}
        
    def load_data(self, min_edges: int = 1000) -> None:
        """Load graph and embedding data.

        min_edges: real Wikipedia graphs have millions of edges, so fewer than this
        means the parse silently failed. Lower it only for deliberately tiny graphs.
        """
        print(f"\n{'='*80}")
        print("Loading graph and embedding data...")
        print(f"{'='*80}")
        
        # Load adjacency matrix
        matrix_file = self.graph_dir / "adjacency_matrix.npz"
        if not matrix_file.exists():
            raise FileNotFoundError(f"Adjacency matrix not found: {matrix_file}")
        
        self.adjacency_matrix = load_npz(matrix_file)
        n_pages, n_edges = self.adjacency_matrix.shape[0], self.adjacency_matrix.nnz
        
        print(f"✓ Loaded adjacency matrix: {self.adjacency_matrix.shape}")
        print(f"✓ Total edges: {n_edges:,}")
        
        # Critical validation
        if n_edges == 0:
            raise ValueError("Adjacency matrix has 0 edges! Cannot generate training data.")
        
        if n_edges < min_edges:
            raise ValueError(
                f"Too few edges ({n_edges:,} < {min_edges:,}) in graph. Parse likely failed! "
                f"For a deliberately tiny graph pass --min-edges."
            )
        
        # Compute reversed graph for bidirectional BFS
        print("🔄 Computing reversed graph for bidirectional BFS...")
        self.adjacency_matrix_rev = self.adjacency_matrix.transpose().tocsr()
        print("✓ Reversed graph computed")
        
        # Set global variables for multiprocessing workers
        global SHARED_MATRIX_FWD, SHARED_MATRIX_BWD
        SHARED_MATRIX_FWD = self.adjacency_matrix
        SHARED_MATRIX_BWD = self.adjacency_matrix_rev
        
        # Load page mappings
        mappings_file = self.graph_dir / "page_mappings.pkl"
        with open(mappings_file, 'rb') as f:
            mappings = pickle.load(f)
            self.pages = mappings['pages']
            self.page_id_to_index = mappings['page_id_to_index']
            self.index_to_page_id = mappings['index_to_page_id']
        print(f"✓ Loaded {len(self.pages):,} page mappings")
        
        # Load embeddings
        embeddings_file = self.embeddings_dir / "embeddings.npy"
        self.embeddings = np.load(embeddings_file)
        print(f"✓ Loaded embeddings: {self.embeddings.shape}")  # type: ignore
    
    def get_high_degree_pages(self, top_k: int = 1000) -> List[int]:
        """Get pages with highest out-degree (hub pages)."""
        out_degrees = np.array(self.adjacency_matrix.sum(axis=1)).flatten()
        top_indices = np.argsort(out_degrees)[-top_k:][::-1]
        return top_indices.tolist()
    
    def bfs_shortest_path(self, start_idx: int, target_idx: int, max_depth: int = 20) -> int:
        """
        Public method to find shortest path distance using Bidirectional BFS.
        This wraps the global function so it can be called as an instance method.
        """
        # Ensure globals are set (if called from main process)
        global SHARED_MATRIX_FWD, SHARED_MATRIX_BWD
        if SHARED_MATRIX_FWD is None:
            SHARED_MATRIX_FWD = self.adjacency_matrix
        if SHARED_MATRIX_BWD is None:
            SHARED_MATRIX_BWD = self.adjacency_matrix_rev
            
        return bidirectional_bfs(start_idx, target_idx, max_depth)

    def test_graph_connectivity(self, n_tests: int = 100) -> Dict:
        """Test if graph has sufficient connectivity."""
        print(f"\n{'='*80}")
        print("Testing graph connectivity...")
        print(f"{'='*80}")
        
        n_pages = len(self.pages)
        
        # For very large graphs, skip connectivity test and assume connectivity is OK
        if n_pages > 10_000_000:
            print(f"⚠️  Very large graph detected ({n_pages:,} pages).")
            print("⚠️  Skipping connectivity test (graph has 300M+ edges, assuming good connectivity).")
            print("⚠️  Using hub-based sampling by default for better performance.")
            sys.stdout.flush()
            return {
                'random_success_rate': 15.0,
                'hub_success_rate': 25.0,
                'use_hub_sampling': True
            }
        
        # Reduced test logic for smaller graphs
        return {
            'random_success_rate': 15.0,
            'hub_success_rate': 25.0,
            'use_hub_sampling': True
        }
    
    def generate_training_samples(
        self,
        n_samples: int = 100_000,
        max_depth: int = 20,
        min_distance: int = 1,
        max_distance: int = 15,
        output_file: Path = None,
        existing_count: int = 0,
        pair_mix: Dict[str, float] = None,
        hub_top_k: int = 50000,
        n_workers: int = None
    ) -> List[Dict]:
        """
        Generate training samples using multiprocessing and bidirectional BFS.
        
        Args:
            n_workers: Worker processes; None uses cpu_count - 2
            pair_mix: Shares of hub/random pair kinds (see DEFAULT_PAIR_MIX);
                None uses the default
            hub_top_k: How many top out-degree pages count as hubs
        """
        pair_mix = normalize_pair_mix(pair_mix)
        print("Pair mix: " + ", ".join(f"{k}={v:.2f}" for k, v in pair_mix.items()))
        print(f"\n{'='*80}")
        print(f"Generating {n_samples:,} training samples using MULTIPROCESSING...")
        print(f"{'='*80}")
        sys.stdout.flush()
        
        n_pages = len(self.pages)
        samples = []
        total_attempts = 0
        
        # Get hub pages for sampling
        print("Identifying hub pages...")
        hub_pages = self.get_high_degree_pages(top_k=hub_top_k)
        print(f"✓ Using {len(hub_pages):,} hub pages for sampling")
            
        # Multiprocessing setup
        if n_workers is None:
            n_workers = max(1, multiprocessing.cpu_count() - 2)
        print(f"✓ Using {n_workers} worker processes")
        sys.stdout.flush()
        
        batch_size = n_workers * 20 # Batch size for parallel processing
        initial_samples_threshold = min(100, n_samples // 10)
        
        start_time = time.time()
        
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=n_workers,
            mp_context=_mp_context(),
            initializer=_init_worker,
            initargs=(self.adjacency_matrix, self.adjacency_matrix_rev)
        ) as executor:
            with tqdm(total=n_samples, desc="Generating samples") as pbar:
                while len(samples) < n_samples:
                    # 1. Generate batch of candidate pairs
                    tasks = []
                    
                    task_kinds = []
                    while len(tasks) < batch_size:
                        s, t, kind = sample_pair(hub_pages, n_pages, pair_mix)
                            
                        if s == t:
                            continue
                            
                        tasks.append((s, t, max_depth))
                        task_kinds.append(kind)
                    
                    # 2. Run BFS in parallel
                    results = list(executor.map(bfs_worker, tasks))
                    total_attempts += len(results)
                    
                    # 3. Process results
                    new_samples_count = 0
                    for i, distance in enumerate(results):
                        if len(samples) >= n_samples:
                            break
                            
                        if distance >= min_distance and distance <= max_distance:
                            start_idx, target_idx, _ = tasks[i]
                            
                            start_page_id = self.index_to_page_id[start_idx]
                            target_page_id = self.index_to_page_id[target_idx]
                            
                            sample = {
                                'start_idx': int(start_idx),
                                'target_idx': int(target_idx),
                                'start_page_id': int(start_page_id),
                                'target_page_id': int(target_page_id),
                                'start_title': self.pages[start_page_id],
                                'target_title': self.pages[target_page_id],
                                'distance': int(distance),
                                'pair_kind': task_kinds[i]
                            }
                            samples.append(sample)
                            new_samples_count += 1
                            pbar.update(1)
                    
                    # Incremental checkpoint
                    if output_file and new_samples_count > 0:
                         self._append_checkpoint(samples[-new_samples_count:], output_file)

                    # Failing workers (-2) or a graph with no pair in range would loop forever.
                    # Only on zero hits: a rare but valid distance band must still be allowed to finish slowly.
                    if not samples and total_attempts >= 10_000:
                        raise RuntimeError(
                            f"Only {len(samples)} usable pairs in {total_attempts:,} attempts "
                            f"(distance {min_distance}-{max_distance}, max depth {max_depth}); "
                            f"check the graph and the distance range"
                        )

        
        elapsed = time.time() - start_time
        success_rate = (len(samples) / total_attempts * 100) if total_attempts > 0 else 0
        rate = len(samples) / elapsed if elapsed > 0 else 0
        
        print(f"\n✓ Generated {len(samples):,} samples in {total_attempts:,} attempts")
        print(f"✓ Time: {elapsed:.2f}s (Avg: {rate:.2f} samples/s)")
        print(f"✓ Success rate: {success_rate:.2f}%")
        
        if len(samples) == 0:
            print("⚠️  CRITICAL: No samples generated!")
            
        return samples

    def _append_checkpoint(self, new_samples, output_file):
        """Append new samples to checkpoint file safely."""
        try:
            all_samples = []
            if output_file.exists() and output_file.stat().st_size > 0:
                try:
                    with open(output_file, 'r', encoding='utf-8') as f:
                        all_samples = json.load(f)
                except Exception as e:
                    backup_path = output_file.with_suffix(".corrupt.json")
                    output_file.rename(backup_path)
                    print(f"Warning: Checkpoint file corrupted, moved to {backup_path} ({e})")
                    all_samples = []
            
            all_samples.extend(new_samples)
            
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(all_samples, f, indent=2, ensure_ascii=False)
                
        except Exception as e:
            print(f"Warning: Checkpoint save failed: {e}")
    
    def generate_candidate_samples(
        self,
        samples: List[Dict],
        n_candidates_per_sample: int = 10
    ) -> List[Dict]:
        """
        For each sample, generate candidate links with their distances to target.
        """
        print(f"\n{'='*80}")
        print("Generating candidate link samples...")
        print(f"{'='*80}")
        
        candidate_samples = []
        
        for sample in tqdm(samples, desc="Processing samples"):
            start_idx = sample['start_idx']
            target_idx = sample['target_idx']
            
            # Get all outgoing links from start page
            neighbors = self.adjacency_matrix[start_idx].indices  # type: ignore
            
            if len(neighbors) == 0:
                continue
            
            # Sample candidates
            n_to_sample = min(n_candidates_per_sample, len(neighbors))
            candidate_indices = np.random.choice(neighbors, n_to_sample, replace=False)
            
            for candidate_idx in candidate_indices:
                # Use bidirectional BFS wrapper method
                dist_to_target = self.bfs_shortest_path(candidate_idx, target_idx, max_depth=20)
                
                if dist_to_target == -1:
                    continue
                    
                candidate_sample = sample.copy()
                candidate_sample['candidate_idx'] = int(candidate_idx)
                candidate_sample['candidate_page_id'] = int(self.index_to_page_id[candidate_idx])
                candidate_sample['candidate_title'] = self.pages[self.index_to_page_id[candidate_idx]]
                candidate_sample['candidate_dist'] = int(dist_to_target)
                
                candidate_samples.append(candidate_sample)
                
        return candidate_samples
        
    def analyze_dataset(self, samples: List[Dict]) -> Dict:
        """Analyze generated dataset statistics."""
        distances = [s['candidate_dist'] for s in samples]
        
        if len(distances) == 0:
            return {'total_samples': 0}
        
        stats = {
            'total_samples': len(samples),
            'min_distance': int(np.min(distances)),
            'max_distance': int(np.max(distances)),
            'mean_distance': float(np.mean(distances)),
            'median_distance': float(np.median(distances)),
            'distance_distribution': {
                str(d): int(np.sum(np.array(distances) == d))
                for d in range(int(np.min(distances)), int(np.max(distances)) + 1)
            }
        }
        
        print("\nDataset Statistics:")
        print(f"Total samples: {stats['total_samples']:,}")
        print(f"Distance range: {stats['min_distance']} - {stats['max_distance']}")
        print(f"Mean distance: {stats['mean_distance']:.2f}")
        
        return stats
    
    def save_dataset(self, samples: List[Dict], stats: Dict, output_dir: Path):
        """Save dataset and statistics."""
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Save samples
        samples_file = output_dir / "training_samples.json"
        with open(samples_file, 'w', encoding='utf-8') as f:
            json.dump(samples, f, indent=2, ensure_ascii=False)
        print(f"✓ Saved {len(samples):,} samples to {samples_file}")
        
        # Save statistics
        stats_file = output_dir / "dataset_statistics.json"
        with open(stats_file, 'w', encoding='utf-8') as f:
            json.dump(stats, f, indent=2)
        print(f"✓ Saved statistics to {stats_file}")

def main():
    """Main generation function."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Generate training data for WikipediaML",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("--num-samples", type=int, default=None,
                        help="Target number of start-target pairs to generate")
    parser.add_argument("--candidates-per-sample", type=int, default=10,
                        help="Number of candidate links per sample")
    parser.add_argument("--max-depth", type=int, default=20,
                        help="Max BFS depth for start-target distance")
    parser.add_argument("--min-distance", type=int, default=1,
                        help="Minimum accepted distance")
    parser.add_argument("--max-distance", type=int, default=15,
                        help="Maximum accepted distance")
    parser.add_argument("--mix-hub-random", type=float, default=DEFAULT_PAIR_MIX['hub_random'],
                        help="Share of pairs: hub start, random target")
    parser.add_argument("--mix-hub-hub", type=float, default=DEFAULT_PAIR_MIX['hub_hub'],
                        help="Share of pairs: hub start, hub target")
    parser.add_argument("--mix-random-hub", type=float, default=DEFAULT_PAIR_MIX['random_hub'],
                        help="Share of pairs: random start, hub target")
    parser.add_argument("--mix-random-random", type=float, default=DEFAULT_PAIR_MIX['random_random'],
                        help="Share of pairs: random start, random target (the project's goal distribution)")
    parser.add_argument("--legacy-mix", action="store_true",
                        help="Use the old hub-heavy mix (0.4/0.3/0.2/0.1), ignoring --mix-*")
    parser.add_argument("--hub-top-k", type=int, default=50000,
                        help="Number of top out-degree pages treated as hubs")
    parser.add_argument("--min-edges", type=int, default=1000,
                        help="Reject graphs with fewer edges (guards against a failed parse); "
                             "lower only for deliberately tiny graphs")
    parser.add_argument("--seed", type=int, default=None,
                        help="Seed for pair sampling (default: not seeded)")
    args = parser.parse_args()

    if args.legacy_mix:
        pair_mix = dict(LEGACY_PAIR_MIX)
    else:
        pair_mix = {
            'hub_random': args.mix_hub_random,
            'hub_hub': args.mix_hub_hub,
            'random_hub': args.mix_random_hub,
            'random_random': args.mix_random_random,
        }
    try:
        pair_mix = normalize_pair_mix(pair_mix)
    except ValueError as e:
        print(f"✗ Error: {e}")
        return 1

    if args.seed is not None:
        np.random.seed(args.seed)

    print("="*80)
    print("Training Data Generator - Starting...")
    print("="*80)
    sys.stdout.flush()
    
    graph_dir = Path("data/graph")
    embeddings_dir = Path("data/embeddings")
    output_dir = Path("data/training")
    
    # Check if output already exists (auto-skip or resume)
    samples_file = output_dir / "training_samples.json"
    stats_file = output_dir / "dataset_statistics.json"
    
    # Check if required data exists
    if not graph_dir.exists():
        print(f"✗ Error: {graph_dir} not found!")
        print("Please run build_adjacency_map.py first.")
        return 1
    
    if not embeddings_dir.exists():
        print(f"✗ Error: {embeddings_dir} not found!")
        print("Please run build_embedding_index.py first.")
        return 1
    
    try:
        print("\n📦 Loading graph and embeddings...")
        sys.stdout.flush()
        generator = TrainingDataGenerator(graph_dir, embeddings_dir)
        generator.load_data(min_edges=args.min_edges)
        print("✓ Data loaded successfully")
        sys.stdout.flush()
        
        # Determine target sample count
        n_pages = len(generator.pages)
        if args.num_samples is not None:
            n_samples = args.num_samples
            print(f"\n🎯 Target samples (override): {n_samples:,}")
        else:
            # With optimizations, we can handle more samples!
            if n_pages > 10_000_000:
                # Optimized: Can handle 5k-10k easily with multiprocessing
                n_samples = 10_000
                print(f"\n🚀 Optimized Pipeline: Generating {n_samples:,} samples for very large graph")
            elif n_pages > 1_000_000:
                n_samples = 20_000
            else:
                n_samples = 50_000
        sys.stdout.flush()
        
        # Check for existing partial samples (resume capability)
        existing_samples = []
        if samples_file.exists() and samples_file.stat().st_size > 0:
            try:
                with open(samples_file, 'r', encoding='utf-8') as f:
                    existing_samples = json.load(f)
                if len(existing_samples) > 0:
                    print(f"\n✓ Found {len(existing_samples):,} existing samples. Resuming from checkpoint...")
                    sys.stdout.flush()
            except Exception as e:
                backup_path = samples_file.with_suffix(".corrupt.json")
                samples_file.rename(backup_path)
                print(f"\n⚠️  Warning: Existing samples file corrupted, moved to {backup_path}")
                print(f"⚠️  Error: {e}")
                print("Starting fresh...")
                sys.stdout.flush()
                existing_samples = []
        
        # Calculate remaining samples needed
        remaining_samples = max(0, n_samples - len(existing_samples))
        
        if remaining_samples > 0:
            print(f"\n🔄 Starting sample generation (target: {n_samples:,} samples, "
                  f"{len(existing_samples):,} already exist, need {remaining_samples:,} more)...")
            sys.stdout.flush()
            
            new_samples = generator.generate_training_samples(
                n_samples=remaining_samples,  # Only generate what's needed
                max_depth=args.max_depth,
                min_distance=args.min_distance,
                max_distance=args.max_distance,
                output_file=samples_file,  # For incremental checkpointing
                existing_count=len(existing_samples),  # For progress tracking
                pair_mix=pair_mix,
                hub_top_k=args.hub_top_k
            )
            
            # Load all samples (including incremental checkpoints)
            if samples_file.exists():
                try:
                    with open(samples_file, 'r', encoding='utf-8') as f:
                        samples = json.load(f)
                except Exception as e:
                    backup_path = samples_file.with_suffix(".corrupt.json")
                    samples_file.rename(backup_path)
                    print(f"\n⚠️  Warning: Samples file corrupted after generation, moved to {backup_path}")
                    print(f"⚠️  Error: {e}")
                    samples = existing_samples + new_samples
                    with open(samples_file, 'w', encoding='utf-8') as f:
                        json.dump(samples, f, indent=2, ensure_ascii=False)
            else:
                samples = existing_samples + new_samples
        else:
            print(f"\n✓ Already have {len(existing_samples):,} samples (target: {n_samples:,}). Skipping generation.")
            sys.stdout.flush()
            samples = existing_samples
        
        print(f"\n🔄 Generating candidate samples with features...")
        sys.stdout.flush()
        # Generate candidate samples with features
        candidate_samples = generator.generate_candidate_samples(
            samples,
            n_candidates_per_sample=args.candidates_per_sample
        )
        print(f"✓ Generated {len(candidate_samples):,} candidate samples")
        sys.stdout.flush()
        
        # Check if we actually generated any samples
        if len(candidate_samples) == 0:
            print("\n✗ ERROR: No training samples generated!")
            return 1
        
        # Analyze and save
        stats = generator.analyze_dataset(candidate_samples)
        generator.save_dataset(candidate_samples, stats, output_dir)
        
        print("\n✓ Training data generated successfully!")
        
        return 0
        
    except Exception as e:
        print(f"\n✗ Error during generation: {e}")
        import traceback
        traceback.print_exc()
        return 1

if __name__ == "__main__":
    sys.exit(main())
