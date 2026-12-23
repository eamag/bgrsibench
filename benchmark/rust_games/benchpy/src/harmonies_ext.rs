//! Harmonies-only methods of `HarmoniesState` (the `harmonies_tools` crate): spliced into the generic class by
//! `harmonies_state_class!` (see `register_games!` in lib.rs), so the generic part stays game-neutral.

use harmonies::bench::color_name;
use harmonies::state::GameState;
use harmonies_tools as ht;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyList};

fn f32_bytes<'py>(py: Python<'py>, xs: &[f32]) -> PyResult<Bound<'py, PyBytes>> {
    PyBytes::new_with(py, xs.len() * 4, |buf| {
        for (chunk, x) in buf.chunks_exact_mut(4).zip(xs) {
            chunk.copy_from_slice(&x.to_ne_bytes());
        }
        Ok(())
    })
}

/// Set bits as a list of ints (a Vec<u8> would become Python bytes).
fn hexes(mask: u32) -> Vec<u32> {
    (0..32u32).filter(|h| mask >> h & 1 == 1).collect()
}

pub fn score_breakdown<'py>(py: Python<'py>, st: &GameState, player: usize) -> PyResult<Bound<'py, PyDict>> {
    let s = ht::score_breakdown(st, player);
    let d = PyDict::new(py);
    d.set_item("trees", s.trees)?;
    d.set_item("mountains", s.mountains)?;
    d.set_item("fields", s.fields)?;
    d.set_item("buildings", s.buildings)?;
    d.set_item("water", s.water)?;
    d.set_item("cards", s.cards)?;
    d.set_item("total", s.total)?;
    Ok(d)
}

pub fn card_progress<'py>(
    py: Python<'py>,
    st: &GameState,
    player: usize,
    market: bool,
    top: usize,
) -> PyResult<Bound<'py, PyList>> {
    let list = PyList::empty(py);
    for c in ht::card_progress_top(st, player, market, top) {
        let d = PyDict::new(py);
        d.set_item("source", if c.source == ht::CardSource::Hand { "hand" } else { "market" })?;
        d.set_item("slot", c.slot)?;
        d.set_item("card_id", c.card_id)?;
        d.set_item("name", c.name)?;
        d.set_item("cubes_placed", c.cubes_placed)?;
        d.set_item("cubes_total", c.cubes_total)?;
        d.set_item("cubes_left", c.cubes_left)?;
        d.set_item("points_now", c.points_now)?;
        d.set_item("next_cube_points", c.next_cube_points)?;
        d.set_item("min_missing", c.min_missing)?;
        d.set_item("placements_at_min", c.placements_at_min)?;
        d.set_item("ready_hexes", hexes(c.ready_hexes))?;
        d.set_item("next_missing", c.next_missing)?;
        d.set_item("placements_at_next", c.placements_at_next)?;
        let best = PyList::empty(py);
        for b in &c.best {
            let bd = PyDict::new(py);
            bd.set_item("cube_hex", b.cube_hex)?;
            bd.set_item("orientation", b.orientation)?;
            bd.set_item("missing", b.missing)?;
            let needs: Vec<(u8, &str, u8, u8)> =
                b.needs.iter().map(|n| (n.hex, color_name(n.color), n.height, n.tokens)).collect();
            bd.set_item("needs", needs)?;
            best.append(bd)?;
        }
        d.set_item("best", best)?;
        list.append(d)?;
    }
    Ok(list)
}

pub fn cube_options(st: &GameState, player: usize) -> Vec<(u32, u16)> {
    ht::cube_options(st, player).iter().map(|o| (o.action, o.points)).collect()
}

pub fn features<'py>(py: Python<'py>, st: &GameState, player: usize, as_bytes: bool) -> PyResult<Bound<'py, PyAny>> {
    let f = ht::features(st, player);
    if as_bytes {
        Ok(f32_bytes(py, &f)?.into_any())
    } else {
        Ok(PyList::new(py, f.iter())?.into_any())
    }
}

pub fn turn_outcomes<'py>(
    py: Python<'py>,
    st: &GameState,
    depot: Option<i64>,
    with_features: bool,
) -> PyResult<Bound<'py, PyDict>> {
    let depot = match depot {
        None => None,
        Some(d) if (0..5).contains(&d) => Some(d as usize),
        Some(d) => return Err(PyValueError::new_err(format!("no depot {d} (0..4)"))),
    };
    let r = ht::turn_outcomes_with(st, depot, with_features).map_err(PyValueError::new_err)?;
    let out = PyDict::new(py);
    out.set_item("player", r.player)?;
    out.set_item("n", r.outcomes.len())?;
    out.set_item("n_features", r.n_features)?;
    let actions: Vec<&[u32]> = r.outcomes.iter().map(|o| o.actions()).collect();
    out.set_item("actions", actions)?;
    let depots: Vec<Option<u8>> = r.outcomes.iter().map(|o| o.depot).collect();
    out.set_item("depots", depots)?;
    let scores: Vec<u16> = r.outcomes.iter().map(|o| o.score).collect();
    out.set_item("scores", scores)?;
    if with_features {
        out.set_item("features", f32_bytes(py, &r.features)?)?;
    } else {
        out.set_item("features", py.None())?;
    }
    Ok(out)
}

/// `HarmoniesState`: the generic state class plus the Harmonies helpers.
macro_rules! harmonies_state_class {
    ($pyname:ident, $ty:ty) => {
        rust_state_class!($pyname, $ty, {
            /// Points per category exactly as the engine scores them:
            /// {"trees", "mountains", "fields", "buildings", "water", "cards", "total"}.
            fn score_breakdown<'py>(&self, py: Python<'py>, player: i64) -> PyResult<Bound<'py, pyo3::types::PyDict>> {
                let p = self.seat_of(player)?;
                crate::harmonies_ext::score_breakdown(py, &self.g.state, p)
            }

            /// Progress of each animal card in `player`'s hand (and of the market cards on `player`'s board if
            /// `market`): cubes, next-cube points, fewest tokens missing for one more habitat, cube spaces ready
            /// now, and up to `top` incomplete placements with their missing (hex, colour, height, tokens).
            #[pyo3(signature = (player, market = false, top = 3))]
            fn card_progress<'py>(
                &self,
                py: Python<'py>,
                player: i64,
                market: bool,
                top: usize,
            ) -> PyResult<Bound<'py, pyo3::types::PyList>> {
                let p = self.seat_of(player)?;
                crate::harmonies_ext::card_progress(py, &self.g.state, p, market, top)
            }

            /// [(action id, points the cube adds now)] for every cube `player` could place now.
            fn cube_options(&self, player: i64) -> PyResult<Vec<(u32, u16)>> {
                let p = self.seat_of(player)?;
                Ok(crate::harmonies_ext::cube_options(&self.g.state, p))
            }

            /// The feature vector from `player`'s point of view: list[float], or the f32 bytes (native byte order,
            /// numpy.frombuffer(b, dtype=numpy.float32)) when `as_bytes`. Names: feature_names().
            #[pyo3(signature = (player, as_bytes = false))]
            fn features<'py>(&self, py: Python<'py>, player: i64, as_bytes: bool) -> PyResult<Bound<'py, PyAny>> {
                let p = self.seat_of(player)?;
                crate::harmonies_ext::features(py, &self.g.state, p, as_bytes)
            }

            /// Names of the features, in vector order.
            #[staticmethod]
            fn feature_names() -> Vec<&'static str> {
                harmonies_tools::feature_names().to_vec()
            }

            /// One-line meaning of each feature, in vector order.
            #[staticmethod]
            fn feature_docs() -> Vec<&'static str> {
                harmonies_tools::feature_docs().to_vec()
            }

            #[classattr]
            #[pyo3(name = "N_FEATURES")]
            fn n_features_attr() -> usize {
                harmonies_tools::N_FEATURES
            }

            /// Every distinct board the player to move can reach by taking depot `depot` (None: every depot, or
            /// the tokens already taken this turn) and placing all its tokens. Returns {"player", "n",
            /// "n_features", "actions": [[ids]], "depots": [int|None], "scores": [mover's total score],
            /// "features": f32 bytes, row-major n x n_features (None if not `features`)}.
            #[pyo3(signature = (depot = None, features = true))]
            fn turn_outcomes<'py>(
                &self,
                py: Python<'py>,
                depot: Option<i64>,
                features: bool,
            ) -> PyResult<Bound<'py, pyo3::types::PyDict>> {
                crate::harmonies_ext::turn_outcomes(py, &self.g.state, depot, features)
            }
        });
    };
}
