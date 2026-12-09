#!/usr/bin/env python3
"""
Beam Search Navigator for Wikipedia
Implements beam search algorithm with hybrid scoring for efficient navigation.
"""

from typing import List, Set, Tuple, Optional, Dict
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
from scipy.sparse import csr_matrix, load_npz
import pickle

from core.hybrid_scorer import HybridScorer


@dataclass(order=True)
class SearchNode:
    """Node in the beam search."""
    score: float
    page_idx: int = field(compare=False)
    path: List[int] = field(compare=False, default_factory=list)
    depth: int = field(compare=False, default=0)


class BeamSearchNavigator:
    """
    Beam Search navigator for Wikipedia.
    Maintains top-k paths at each step to balance exploration and efficiency.
    
    Optional target in-link shortcut (``use_inlinks``): the graph is local, so the
    set of pages that link directly to the target (and, with ``inlink_hops=2``, the
    pages linking to those) is known exactly. As soon as a beam node has a neighbor
    in that set, the rest of the path is certain and the search finishes without
    relying on the heuristic for the last step(s).
    """
    
    def __init__(
        self,
        adjacency_matrix: csr_matrix,
        page_mappings: dict,
        hybrid_scorer: HybridScorer,
        beam_width: int = 10,
        max_depth: int = 20,
        use_inlinks: bool = False,
        inlink_hops: int = 1
    ):
        """
        Initialize beam search navigator.
        
        Args:
            adjacency_matrix: Graph adjacency matrix
            page_mappings: Page ID to index mappings
            hybrid_scorer: Hybrid scoring system
            beam_width: Number of paths to maintain (k)
            max_depth: Maximum search depth (max number of links in a path)
            use_inlinks: Use the target's incoming links to finish paths exactly.
                Needs the transposed graph (built lazily on first use; this roughly
                doubles graph memory on the full Wikipedia graph).
            inlink_hops: 1 = pages one link away from the target,
                2 = also pages two links away
        """
        if inlink_hops not in (1, 2):
            raise ValueError("inlink_hops must be 1 or 2")
        
        self.adjacency_matrix = adjacency_matrix
        # Sorted row indices allow binary search for the "is target a neighbor" check
        if not self.adjacency_matrix.has_sorted_indices:
            self.adjacency_matrix.sort_indices()
        self.pages = page_mappings['pages']
        self.page_id_to_index = page_mappings['page_id_to_index']
        self.index_to_page_id = page_mappings['index_to_page_id']
        self.hybrid_scorer = hybrid_scorer
        self.beam_width = beam_width
        self.max_depth = max_depth
        self.use_inlinks = use_inlinks
        self.inlink_hops = inlink_hops
        self._adjacency_csc = None  # transpose view, built lazily for in-links
    
    # ------------------------------------------------------------------
    # Graph access helpers
    # ------------------------------------------------------------------
    def _neighbors_array(self, page_idx: int) -> np.ndarray:
        """Outgoing links of a page as a sorted index array (no copy)."""
        if page_idx < 0 or page_idx >= self.adjacency_matrix.shape[0]:  # type: ignore
            return np.empty(0, dtype=self.adjacency_matrix.indices.dtype)
        indptr = self.adjacency_matrix.indptr
        return self.adjacency_matrix.indices[indptr[page_idx]:indptr[page_idx + 1]]
    
    def get_neighbors(self, page_idx: int) -> List[int]:
        """
        Get outgoing links from a page.
        
        Args:
            page_idx: Page index
            
        Returns:
            List of neighbor indices
        """
        return list(self._neighbors_array(page_idx))
    
    @staticmethod
    def _contains(sorted_array: np.ndarray, value: int) -> bool:
        """Binary-search membership test on a sorted index array."""
        pos = int(np.searchsorted(sorted_array, value))
        return pos < len(sorted_array) and int(sorted_array[pos]) == value
    
    @staticmethod
    def _isin_sorted(values: np.ndarray, sorted_array: np.ndarray) -> np.ndarray:
        """Boolean mask: which ``values`` occur in ``sorted_array``."""
        if len(values) == 0 or len(sorted_array) == 0:
            return np.zeros(len(values), dtype=bool)
        pos = np.searchsorted(sorted_array, values)
        pos[pos == len(sorted_array)] = 0
        return sorted_array[pos] == values
    
    def get_predecessors(self, page_idx: int) -> np.ndarray:
        """Pages that link TO ``page_idx`` (sorted index array)."""
        if self._adjacency_csc is None:
            self._adjacency_csc = self.adjacency_matrix.tocsc()
            if not self._adjacency_csc.has_sorted_indices:
                self._adjacency_csc.sort_indices()
        indptr = self._adjacency_csc.indptr
        return self._adjacency_csc.indices[indptr[page_idx]:indptr[page_idx + 1]]
    
    def target_inlink_sets(
        self,
        target_idx: int,
        hops: int = 1
    ) -> Tuple[np.ndarray, Optional[np.ndarray]]:
        """
        Pages exactly known to reach the target in 1 (and optionally 2) links.
        
        Returns:
            (one_hop, two_hop): sorted index arrays. ``two_hop`` is None when
            ``hops < 2``; otherwise it holds pages that link to a ``one_hop`` page.
        """
        one_hop = np.asarray(self.get_predecessors(target_idx))
        two_hop = None
        if hops >= 2:
            if len(one_hop) > 0:
                two_hop = np.unique(np.concatenate(
                    [self.get_predecessors(int(p)) for p in one_hop]
                ))
            else:
                two_hop = np.empty(0, dtype=one_hop.dtype)
        return one_hop, two_hop
    
    def _inlink_completion(
        self,
        beam: List[SearchNode],
        target_idx: int,
        one_hop: np.ndarray,
        two_hop: Optional[np.ndarray],
        depth: int,
        visited: Set[int]
    ) -> Optional[Tuple[SearchNode, List[int]]]:
        """
        Try to finish the path exactly through the target's in-link sets.
        
        Shorter completions win: all beam nodes are checked for a 2-link completion
        (neighbor -> target) before any 3-link completion
        (neighbor -> one-hop page -> target). A completion is only used if the
        final path stays within ``max_depth`` links.
        
        Returns:
            (beam node, remaining page indices up to and including the target),
            or None if no exact completion is available
        """
        # A beam node that links to the target directly is handled by the caller
        # (shortest possible), so do not shortcut past it.
        for node in beam:
            if self._contains(self._neighbors_array(node.page_idx), target_idx):
                return None
        
        if depth + 2 <= self.max_depth:
            for node in beam:
                neighbors = self._neighbors_array(node.page_idx)
                for via in neighbors[self._isin_sorted(neighbors, one_hop)]:
                    via = int(via)
                    if via not in visited:
                        return node, [via, target_idx]
        
        if two_hop is not None and depth + 3 <= self.max_depth:
            for node in beam:
                neighbors = self._neighbors_array(node.page_idx)
                for via in neighbors[self._isin_sorted(neighbors, two_hop)]:
                    via = int(via)
                    if via in visited:
                        continue
                    second = self._neighbors_array(via)
                    for mid in second[self._isin_sorted(second, one_hop)]:
                        mid = int(mid)
                        if mid not in visited and mid != via:
                            return node, [via, mid, target_idx]
        return None
    
    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------
    def _search(
        self,
        start_page_id: int,
        target_page_id: int,
        verbose: bool = False
    ) -> Tuple[Optional[List[int]], Dict]:
        """Single search body shared by ``search`` and ``search_with_stats``."""
        stats = {
            'nodes_expanded': 0,
            'nodes_visited': 0,
            'max_beam_size': 0,
            'success': False,
            'path_length': 0,
            'inlink_shortcut': False
        }
        
        # Convert to indices
        if start_page_id not in self.page_id_to_index:
            if verbose:
                print(f"✗ Start page {start_page_id} not in graph")
            return None, stats
        
        if target_page_id not in self.page_id_to_index:
            if verbose:
                print(f"✗ Target page {target_page_id} not in graph")
            return None, stats
        
        start_idx = self.page_id_to_index[start_page_id]
        target_idx = self.page_id_to_index[target_page_id]
        
        if start_idx == target_idx:
            stats['success'] = True
            stats['path_length'] = 1
            return [start_page_id], stats
        
        if verbose:
            print(f"\n{'='*80}")
            print(f"Beam Search: {self.pages[start_page_id]} → {self.pages[target_page_id]}")
            print(f"Beam width: {self.beam_width}, Max depth: {self.max_depth}")
            if self.use_inlinks:
                print(f"Target in-links: on ({self.inlink_hops} hop)")
            print(f"{'='*80}")
        
        def finish(path: List[int]) -> Tuple[List[int], Dict]:
            stats['success'] = True
            stats['path_length'] = len(path)
            if verbose:
                print(f"\n✓ Target found! Path length: {len(path)}")
                print(f"  Path: {' → '.join([self.pages[pid] for pid in path])}")
            return path, stats
        
        one_hop: Optional[np.ndarray] = None
        two_hop: Optional[np.ndarray] = None
        if self.use_inlinks:
            one_hop, two_hop = self.target_inlink_sets(target_idx, self.inlink_hops)
            if verbose:
                extra = f", 2-hop: {len(two_hop):,}" if two_hop is not None else ""
                print(f"  Target in-links: {len(one_hop):,}{extra}")
        
        # Initialize beam with start node
        beam: List[SearchNode] = [
            SearchNode(score=0.0, page_idx=start_idx, path=[start_page_id], depth=0)
        ]
        
        # Track visited pages globally to avoid cycles
        visited: Set[int] = {start_idx}
        
        # Search
        for depth in range(self.max_depth):
            if verbose:
                print(f"\nDepth {depth + 1}:")
                print(f"  Beam size: {len(beam)}")
            
            # Exact completion through the target's in-links (if enabled)
            if one_hop is not None:
                tail_owner = self._inlink_completion(
                    beam, target_idx, one_hop, two_hop, depth, visited
                )
                if tail_owner is not None:
                    owner, tail = tail_owner
                    stats['nodes_expanded'] += 1
                    stats['inlink_shortcut'] = True
                    return finish(
                        owner.path + [self.index_to_page_id[i] for i in tail]
                    )
            
            # Expand all nodes in current beam. Candidates are kept as flat arrays
            # and only the top-k are turned into SearchNode objects.
            parents: List[SearchNode] = []
            cand_indices: List[np.ndarray] = []
            cand_scores: List[np.ndarray] = []
            cand_parent: List[np.ndarray] = []
            
            for node in beam:
                stats['nodes_expanded'] += 1
                current_idx = node.page_idx
                neighbors = self._neighbors_array(current_idx)
                
                if verbose:
                    print(f"  Expanding {self.pages[self.index_to_page_id[current_idx]]}: {len(neighbors)} neighbors")
                
                # Check if target is in neighbors (binary search on sorted row)
                if self._contains(neighbors, target_idx):
                    return finish(node.path + [target_page_id])
                
                # Drop already visited pages, then score the rest in one batch
                if len(neighbors) == 0:
                    continue
                fresh_mask = np.fromiter(
                    (int(n) not in visited for n in neighbors),
                    dtype=bool, count=len(neighbors)
                )
                fresh = neighbors[fresh_mask]
                if len(fresh) == 0:
                    continue
                
                scores = self.hybrid_scorer.score_candidates_array(
                    start_idx=current_idx,
                    target_idx=target_idx,
                    candidate_indices=fresh,
                    current_depth=depth
                )
                cand_indices.append(fresh)
                cand_scores.append(np.asarray(scores, dtype=np.float64))
                cand_parent.append(np.full(len(fresh), len(parents), dtype=np.int64))
                parents.append(node)
            
            if not cand_indices:
                if verbose:
                    print(f"\n✗ No more candidates to explore")
                return None, stats
            
            all_indices = np.concatenate(cand_indices)
            all_scores = np.concatenate(cand_scores)
            all_parent = np.concatenate(cand_parent)
            
            # Select top-k candidates for next beam (stable: ties keep expansion order)
            order = np.argsort(all_scores, kind='stable')[:self.beam_width]
            beam = []
            for pos in order:
                neighbor_idx = int(all_indices[pos])
                parent = parents[int(all_parent[pos])]
                beam.append(SearchNode(
                    score=float(all_scores[pos]),
                    page_idx=neighbor_idx,
                    path=parent.path + [self.index_to_page_id[neighbor_idx]],
                    depth=depth + 1
                ))
            stats['max_beam_size'] = max(stats['max_beam_size'], len(beam))
            
            # Update visited set
            for node in beam:
                visited.add(node.page_idx)
            stats['nodes_visited'] = len(visited)
            
            if verbose:
                print(f"  Top candidate: {self.pages[self.index_to_page_id[beam[0].page_idx]]} (score: {beam[0].score:.4f})")
        
        if verbose:
            print(f"\n✗ Target not found within {self.max_depth} steps")
        
        return None, stats
    
    def search(
        self,
        start_page_id: int,
        target_page_id: int,
        verbose: bool = False
    ) -> Optional[List[int]]:
        """
        Perform beam search from start to target.
        
        Args:
            start_page_id: Starting page ID
            target_page_id: Target page ID
            verbose: Print search progress
            
        Returns:
            Path as list of page IDs, or None if not found
        """
        path, _ = self._search(start_page_id, target_page_id, verbose=verbose)
        return path
    
    def search_with_stats(
        self,
        start_page_id: int,
        target_page_id: int,
        verbose: bool = False
    ) -> Tuple[Optional[List[int]], Dict]:
        """
        Perform beam search and return statistics.
        
        Args:
            start_page_id: Starting page ID
            target_page_id: Target page ID
            verbose: Print search progress
            
        Returns:
            Tuple of (path, statistics)
        """
        return self._search(start_page_id, target_page_id, verbose=verbose)


def load_beam_search_navigator(
    graph_dir: Path,
    model_path: Path,
    embeddings_dir: Path,
    beam_width: int = 10,
    max_depth: int = 20,
    use_inlinks: bool = False,
    inlink_hops: int = 1,
    **scorer_kwargs
) -> BeamSearchNavigator:
    """
    Load beam search navigator with all required components.
    
    Args:
        graph_dir: Directory containing graph data
        model_path: Path to trained MLP model
        embeddings_dir: Directory containing embeddings
        beam_width: Beam width for search
        max_depth: Maximum search depth
        use_inlinks: Finish paths exactly through the target's incoming links
        inlink_hops: 1 or 2 (how far back from the target the exact set goes)
        **scorer_kwargs: Additional arguments for HybridScorer
        
    Returns:
        Initialized BeamSearchNavigator
    """
    # Load adjacency matrix
    matrix_file = graph_dir / "adjacency_matrix.npz"
    adjacency_matrix = load_npz(matrix_file)
    
    # Load page mappings
    mappings_file = graph_dir / "page_mappings.pkl"
    with open(mappings_file, 'rb') as f:
        page_mappings = pickle.load(f)
    
    # Load hybrid scorer
    from core.hybrid_scorer import load_hybrid_scorer
    hybrid_scorer = load_hybrid_scorer(
        model_path=model_path,
        embeddings_dir=embeddings_dir,
        graph_dir=graph_dir,
        **scorer_kwargs
    )
    
    # Create navigator
    navigator = BeamSearchNavigator(
        adjacency_matrix=adjacency_matrix,
        page_mappings=page_mappings,
        hybrid_scorer=hybrid_scorer,
        beam_width=beam_width,
        max_depth=max_depth,
        use_inlinks=use_inlinks,
        inlink_hops=inlink_hops
    )
    
    return navigator


if __name__ == "__main__":
    # Test beam search
    print("Testing Beam Search Navigator...")
    
    graph_dir = Path("data/graph")
    model_path = Path("models/checkpoints/mlp_scorer_best.pt")
    embeddings_dir = Path("data/embeddings")
    
    if all(p.exists() for p in [graph_dir, model_path, embeddings_dir]):
        navigator = load_beam_search_navigator(
            graph_dir=graph_dir,
            model_path=model_path,
            embeddings_dir=embeddings_dir,
            beam_width=10,
            max_depth=15
        )
        
        print(f"✓ Beam search navigator loaded")
        print(f"✓ Graph size: {navigator.adjacency_matrix.shape[0]:,} pages")  # type: ignore
        print(f"✓ Beam width: {navigator.beam_width}")
        print(f"✓ Max depth: {navigator.max_depth}")
    else:
        print("✗ Required files not found. Run full pipeline first.")