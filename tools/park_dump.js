// Read-only map reader. Python injects validated inclusive region coordinates.
// Always run in a disposable copy/profile, never the player's live game.
var region = REGION_PLACEHOLDER;
registerPlugin({
    name: 'generide-park-dump', version: '1.0', authors: ['generide'],
    type: 'local', licence: 'MIT', targetApiVersion: 34,
    main: function () {
        try {
            var x0 = region[0], y0 = region[1], x1 = region[2], y1 = region[3];
            var size = [map.size.x, map.size.y];
            if (x0 < 0 || y0 < 0 || x1 < x0 || y1 < y0 ||
                x1 >= size[0] || y1 >= size[1]) {
                console.log('GENERIDE_PARK_ERROR|bounds'); return;
            }
            console.log('GENERIDE_PARK|' + JSON.stringify({
                version: 1, map_size: size, bounds: region
            }));
            for (var y = y0; y <= y1; y++) {
                for (var x = x0; x <= x1; x++) {
                    var tile = map.getTile(x, y);
                    if (!tile) { console.log('GENERIDE_PARK_ERROR|missing tile'); return; }
                    var elements = [];
                    for (var i = 0; i < tile.numElements; i++) {
                        var e = tile.getElement(i);
                        var record = {type: e.type, baseHeight: e.baseHeight,
                                      clearanceHeight: e.clearanceHeight};
                        if (e.type === 'surface') {
                            record.slope = e.slope;
                            record.ownership = e.ownership;
                            record.waterHeight = e.waterHeight;
                        }
                        if (e.type === 'small_scenery' || e.type === 'large_scenery' ||
                            e.type === 'wall') { record.object = e.object; }
                        elements.push(record);
                    }
                    console.log('GENERIDE_TILE|' + JSON.stringify({x: x, y: y, elements: elements}));
                }
            }
            console.log('GENERIDE_PARK_DONE');
        } catch (_) {
            console.log('GENERIDE_PARK_ERROR|read failed');
        }
    }
});
