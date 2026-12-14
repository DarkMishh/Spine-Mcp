# Plan detail around the action

Start with the supplied art and the requested movement. Build a short table for the shot with one row per meaningful detail: **part, visual role, art needed, parent or contact, technique, timing, review pose**. Prioritize details that change the silhouette, convey force or mood, establish contact, or cross another part. Check them at the game's intended display size. Add fine motion where it reads clearly.

| Detail | Choose controls and artwork | Review |
| --- | --- | --- |
| Feet, paws, and toes | Start with upper/lower limb and paw pivots. Author contact and push-off poses, using an IK target when available and helpful. Add a toe roll or a foreshortened paw state when the angle changes. | Compare the planted phase against ground or scroll speed. Check toes at push-off and look for gaps at the wrist or ankle. |
| Fingers, grips, and tools | Separate an independently moving finger or use a clear grip silhouette swap. Keep the prop rigid, attach it to a stable grip point, and use separate front and back layers where fingers wrap around it. Match the grip transform at handoffs. | Check contact, depth, and silhouette during release, regrip, and handoffs. |
| Tail, hair, ears, cloth, and fur | Anchor the root to its driver. Use a short bone chain or localized mesh for the parts that bend. Give related sections different delays and settle after the primary action. Reconstruct the strip or surface uncovered at maximum swing. | Inspect bends for folds, sharp stretch, exposed holes, or the whole chain moving in sync. |
| Armor, straps, jewelry, and accessories | Keep hard shapes rigid. Put pivots at their attachments, hinges, or suspension points. Add separate flexible segments for a strap or chain when they read at game size. | Check hinge alignment, attachment points, depth changes, and clipping through the character. |
| Face and gaze | Separate brows, lids, lashes, iris and mouth as needed. Use lids or discrete closed states to cover the iris. Register mouth states to the muzzle and use jaw motion where the silhouette requires it. For speech, use supplied audio or timing for mouth keys. | Check the blink silhouette, gaze direction, mouth alignment, and likeness in the widest expression. |
| Surface details and effects | Keep markings bound to the same surface. Animate a glow, emissive accent, or small effect separately when it changes independently. Use named events for requested gameplay or audio triggers and place them at the actual contact or cue. | Check visibility at target scale and confirm a trigger fires once per intended beat. |

## Example with multiple detail passes

For a fox sprint, block reach, forepaw contact, compression, hind push-off, and flight. Set paw and toe motion from those poses. Give the tail and scarf different delays, with their roots following the torso and neck respectively. Check whether an ear flick adds a readable accent near landing and whether the front and far legs need a draw-order change during crossover. Add a blink only where it serves the expression and leaves the action readable. Scrub the two contact poses and the crossover, then review the seam while looping at gameplay speed.

## Review by motion type

- A loop needs a continuous seam in pose and apparent velocity. Check attachment state, depth, and the timing of events on both sides of the seam.
- A contact action needs the contact point to stay coherent until release. Review in the same coordinate frame the game uses.
- An expression or silhouette swap needs consistent landmarks across states. Inspect both consecutive frames and playback.
- A one-shot needs a readable beginning, action, and settle. Review how it enters and returns to the surrounding pose when transitions are in scope.
