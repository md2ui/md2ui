<!-- A picture, a `|||` divider, then text between a `...` line above and a
     `...` line below: the springs centre that text against the picture. In a
     weighted row the weights size the cells and the springs still centre,
     whatever the number of lines. Every row below should show its text block
     on the picture's vertical middle. -->

<!-- Weighted, one line. -->
;;;
![Plate](https://images.unsplash.com/photo-1559847844-5315695dadae?w=1200&md2ui.aspect_ratio=4:3)
||| 1.5 >
...
**The tasting menu, reimagined**
...
;;;

<!-- Weighted, two lines: the region is split into its lines, and both keep
     the region's place. -->
![Plate](https://images.unsplash.com/photo-1559847844-5315695dadae?w=1200&md2ui.aspect_ratio=4:3)
||| 1.5 >
...
[
The tasting menu, reimagined
Pujol reopens with a menu built around its mole madre.
]
...
;;;

<!-- Weighted, three lines, a plain `||| 1`. -->
![Plate](https://images.unsplash.com/photo-1559847844-5315695dadae?w=1200&md2ui.aspect_ratio=4:3)
||| 1
...
[
**The tasting menu, reimagined**
Pujol reopens with a menu built around its mole madre.
[Book a table](/book)
]
...
;;;

<!-- Weighted, one line that stacks into a title and a body. -->
![Plate](https://images.unsplash.com/photo-1559847844-5315695dadae?w=1200&md2ui.aspect_ratio=4:3)
||| 1.5 >
...
**The tasting menu, reimagined** : Pujol reopens with a menu built around its mole madre.
...
;;;

<!-- The control: no weight. The row sizes the picture to its content and
     centres the same three lines exactly once. -->
![Plate](https://images.unsplash.com/photo-1559847844-5315695dadae?w=1200&md2ui.aspect_ratio=4:3)
|||
...
[
**The tasting menu, reimagined**
Pujol reopens with a menu built around its mole madre.
[Book a table](/book)
]
...
;;;
